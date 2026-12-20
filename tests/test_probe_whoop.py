from datetime import datetime
from email.message import Message
from io import BytesIO
from urllib.error import HTTPError

import pytest

from backend.probe_whoop import USER_AGENT, collection, compare, oauth_error_summary, shifted_field_diagnostics, shifted_key_diagnostics, unmatched_time_diagnostics


def test_v2_sample_matches_csv_units_and_local_times():
    cycle_start = datetime(2026, 12, 10, 8)
    api = {
        "cycles": [{"id": 12, "start": "2026-12-10T07:00:00.774Z", "timezone_offset": "+01:00"}],
        "recovery": [{
            "cycle_id": 12, "score_state": "SCORED",
            "score": {"recovery_score": 72, "hrv_rmssd_milli": 47.49, "resting_heart_rate": 55},
        }],
        "sleeps": [{
            "start": "2026-12-10T00:00:00.300Z", "end": "2026-12-10T07:00:00.774Z",
            "timezone_offset": "+01:00", "nap": False,
            "score": {"stage_summary": {
                "total_light_sleep_time_milli": 10_800_000,
                "total_slow_wave_sleep_time_milli": 7_200_000,
                "total_rem_sleep_time_milli": 7_200_000,
            }},
        }],
        "workouts": [{
            "start": "2026-12-10T17:00:00.300Z", "end": "2026-12-10T18:00:00.900Z",
            "timezone_offset": "+01:00", "sport_name": "strength training",
            "score": {"strain": 11.2},
        }],
    }
    local = (
        [(cycle_start, "UTC+01:00", 72, 47, 55)],
        [(datetime(2026, 12, 10, 1), cycle_start, 420, False)],
        [(datetime(2026, 12, 10, 18), datetime(2026, 12, 10, 19), "Strength Training", 60, 11.2)],
    )
    assert compare(api, local) == {
        "recovery": (1, 1, 0), "sleeps": (1, 1, 0), "workouts": (1, 1, 0)
    }


def test_pending_recovery_is_missing_not_zero():
    api = {
        "cycles": [{"id": 12, "start": "2026-12-10T07:00:00Z", "timezone_offset": "+01:00"}],
        "recovery": [{"cycle_id": 12, "score_state": "PENDING_SCORE"}],
        "sleeps": [], "workouts": [],
    }
    local = ([(datetime(2026, 12, 10, 8), "UTC+01:00", None, None, None)], [], [])
    assert compare(api, local)["recovery"] == (1, 1, 0)


def test_utc_z_and_zero_offset_refer_to_the_same_cycle():
    api = {
        "cycles": [{"id": 12, "start": "2026-12-10T07:00:00Z", "timezone_offset": "+00:00"}],
        "recovery": [{"cycle_id": 12, "score_state": "PENDING_SCORE"}],
        "sleeps": [], "workouts": [],
    }
    local = ([(datetime(2026, 12, 10, 7), "UTCZ", None, None, None)], [], [])
    assert compare(api, local)["recovery"] == (1, 1, 0)


def test_hrv_uses_csv_truncation_and_reports_real_difference():
    api = {
        "cycles": [{"id": 12, "start": "2026-12-10T07:00:00Z", "timezone_offset": "+01:00"}],
        "recovery": [{
            "cycle_id": 12, "score_state": "SCORED",
            "score": {"recovery_score": 72, "hrv_rmssd_milli": 47.6, "resting_heart_rate": 55},
        }],
        "sleeps": [], "workouts": [],
    }
    local = ([(datetime(2026, 12, 10, 8), "UTC+01:00", 72, 47, 55)], [], [])
    results, details, hrv = compare(api, local, with_fields=True)
    assert results["recovery"] == (1, 1, 0)
    assert details["recovery"]["hrv_ms"] == 0
    assert hrv["csv_equals_truncated_api"] == 1
    assert hrv["csv_equals_rounded_api"] == 0
    assert hrv["within_one_ms"] == 1
    api["recovery"][0]["score"]["hrv_rmssd_milli"] = 48.1
    results, details, _ = compare(api, local, with_fields=True)
    assert results["recovery"] == (1, 1, 1)
    assert details["recovery"]["hrv_ms"] == 1


def test_distinct_second_does_not_match_another_sleep():
    api = {
        "cycles": [], "recovery": [], "workouts": [],
        "sleeps": [{
            "start": "2026-12-10T00:00:02.300Z", "end": "2026-12-10T07:00:00.774Z",
            "timezone_offset": "+01:00", "nap": False, "score": None,
        }],
    }
    local = ([], [(datetime(2026, 12, 10, 1), datetime(2026, 12, 10, 8), None, False)], [])
    assert compare(api, local)["sleeps"] == (1, 0, 0)


def test_unmatched_times_are_classified_by_cycle_and_nearest_workout():
    api = {
        "cycles": [{"id": 12, "start": "2026-12-10T07:00:00Z", "timezone_offset": "+01:00"}],
        "recovery": [],
        "sleeps": [{
            "cycle_id": 12, "start": "2026-12-10T00:00:00.774Z",
            "end": "2026-12-10T07:00:00.774Z", "timezone_offset": "+01:00", "nap": False,
        }],
        "workouts": [{
            "start": "2026-12-10T17:00:00.774Z", "end": "2026-12-10T18:00:00.774Z",
            "timezone_offset": "+01:00", "sport_name": "running",
        }],
    }
    local = (
        [],
        [(datetime(2026, 12, 10, 1, 0, 1), datetime(2026, 12, 10, 8, 0, 1),
          420, False, datetime(2026, 12, 10, 8), "UTC+01:00")],
        [(datetime(2026, 12, 10, 18, 0, 1), datetime(2026, 12, 10, 19, 0, 1),
          "Running", 60, 10, datetime(2026, 12, 10, 8), "UTC+01:00")],
    )
    sleep, workout = unmatched_time_diagnostics(api, local)
    assert sleep["cycle_candidate"] == 1
    assert sleep["start_<=1s"] == sleep["end_<=1s"] == 1
    assert workout["start_<=1s"] == workout["end_<=1s"] == 1
    assert workout["nearby_activity_equal"] == 1


def test_unmatched_times_distinguish_one_hour_clock_shift():
    api = {
        "cycles": [{"id": 12, "start": "2026-07-10T06:00:00Z", "timezone_offset": "+02:00"}],
        "recovery": [],
        "sleeps": [{
            "cycle_id": 12, "start": "2026-07-09T22:00:00Z",
            "end": "2026-07-10T06:00:00Z", "timezone_offset": "+02:00", "nap": False,
        }],
        "workouts": [{
            "start": "2026-07-10T16:00:00Z", "end": "2026-07-10T17:00:00Z",
            "timezone_offset": "+02:00", "sport_name": "running",
        }],
    }
    local = (
        [],
        [(datetime(2026, 7, 9, 23), datetime(2026, 7, 10, 7), 420,
          False, datetime(2026, 7, 10, 8), "UTC+02:00")],
        [(datetime(2026, 7, 10, 17), datetime(2026, 7, 10, 18),
          "Running", 60, 10, datetime(2026, 7, 10, 8), "UTC+02:00")],
    )
    sleep, workout = unmatched_time_diagnostics(api, local)
    for counts in (sleep, workout):
        assert counts["start_shift_+1h"] == 1
        assert counts["end_shift_+1h"] == 1
        assert counts["same_start_end_shift"] == 1


def test_shifted_keys_require_unique_start_and_end_pair():
    api = [
        {"start": "2026-07-10T16:00:00Z", "end": "2026-07-10T17:00:00Z", "timezone_offset": "+02:00"},
        {"start": "2026-07-11T16:00:00Z", "end": "2026-07-11T17:00:00Z", "timezone_offset": "+02:00"},
    ]
    csv = [
        (datetime(2026, 7, 10, 19), datetime(2026, 7, 10, 20), "Running", 60, 10, None, "UTC+02:00"),
        (datetime(2026, 7, 11, 19), datetime(2026, 7, 11, 20), "Running", 60, 10, None, "UTC+02:00"),
        (datetime(2026, 7, 11, 19), datetime(2026, 7, 11, 20), "Running", 60, 10, None, "UTC+02:00"),
    ]
    counts, offsets = shifted_key_diagnostics(api, csv, offset_index=6)
    assert counts["shifted_+1h"] == 1
    assert counts["ambiguous_shifted_+1h"] == 1
    assert counts["csv_unmatched"] == 2
    assert offsets[("+02:00", "+02:00")] == 1


def test_shifted_workout_fields_are_checked_on_unique_pairs():
    api = [{
        "start": "2026-07-10T16:00:00Z", "end": "2026-07-10T17:00:00Z",
        "timezone_offset": "+02:00", "sport_name": "Running", "score": {"strain": 10},
    }]
    csv = [(
        datetime(2026, 7, 10, 19), datetime(2026, 7, 10, 20),
        "Running", 60, 10, None, "UTC+03:00",
    )]
    counts, offsets, pairs = shifted_key_diagnostics(api, csv, offset_index=6, with_pairs=True)
    assert counts["shifted_+1h"] == 1
    assert offsets[("+02:00", "+03:00")] == 1
    assert shifted_field_diagnostics(pairs, sleep=False)["records_with_difference"] == 0


def test_shifted_workout_diagnostic_summarizes_name_change_and_extra_position():
    api = [
        {"start": "2026-07-10T16:00:00Z", "end": "2026-07-10T17:00:00Z",
         "timezone_offset": "+02:00", "sport_name": "Gym", "score": {"strain": 10}},
        {"start": "2026-07-12T16:00:00Z", "end": "2026-07-12T17:00:00Z",
         "timezone_offset": "+02:00", "sport_name": "Running", "score": {"strain": 10}},
    ]
    csv = [(
        datetime(2026, 7, 10, 19), datetime(2026, 7, 10, 20),
        "Strength training", 60, 10, None, "UTC+03:00",
    )]
    counts, _, pairs = shifted_key_diagnostics(api, csv, offset_index=6, with_pairs=True)
    assert counts["unmatched_after_csv_range"] == 1
    fields = shifted_field_diagnostics(pairs, sleep=False)
    assert fields["activity"] == fields["records_with_difference"] == 1
    assert fields["distinct_activity_mismatch_pairs"] == 1


def test_oauth_error_diagnostic_does_not_expose_response_details():
    headers = Message()
    headers["Content-Type"] = "application/json"
    error = HTTPError(
        "https://api.prod.whoop.com/oauth/oauth2/token", 403, "Forbidden", headers,
        BytesIO(b'{"error":"invalid_client","error_description":"private credential"}'),
    )
    summary = oauth_error_summary(error)
    assert "HTTP 403" in summary
    assert "invalid_client" in summary
    assert "private credential" not in summary


@pytest.mark.parametrize("host", ["127.0.0.1", "::1"])
def test_oauth_callback_accepts_both_localhost_addresses(monkeypatch, tmp_path, host):
    import http.client
    import ssl
    import subprocess
    from urllib.parse import parse_qs, urlencode, urlsplit

    from backend.probe_whoop import oauth_code

    cert, key = tmp_path / "cert.pem", tmp_path / "key.pem"
    subprocess.run([
        "openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
        "-subj", "/CN=localhost", "-addext", "subjectAltName=DNS:localhost",
        "-keyout", str(key), "-out", str(cert),
    ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def open_browser(url):
        state = parse_qs(urlsplit(url).query)["state"][0]
        connection = http.client.HTTPSConnection(host, 8766, context=ssl._create_unverified_context())
        connection.request("GET", "/whoop/callback?" + urlencode({"code": "synthetic-code", "state": state}))
        assert connection.getresponse().status == 200
        connection.close()
        return True

    monkeypatch.setattr("backend.probe_whoop.webbrowser.open", open_browser)
    assert oauth_code("synthetic-client", cert, key) == "synthetic-code"


def test_collection_uses_the_same_client_identity_as_token_exchange(monkeypatch):
    def respond(request, timeout):
        assert request.get_header("User-agent") == USER_AGENT
        assert request.get_header("Authorization") == "Bearer synthetic-token"
        return BytesIO(b'{"records":[],"next_token":null}')

    monkeypatch.setattr("backend.probe_whoop.urllib.request.urlopen", respond)
    assert collection(
        "synthetic-token", "cycles", "/developer/v2/cycle",
        "2026-12-01T00:00:00Z", "2026-12-02T00:00:00Z",
    ) == []


def test_history_pagination_reads_all_pages_and_rejects_repeated_cursor(monkeypatch):
    responses = iter([
        b'{"records":[{"id":1}],"next_token":"next"}',
        b'{"records":[{"id":2}],"next_token":null}',
    ])

    def respond(request, timeout):
        return BytesIO(next(responses))

    monkeypatch.setattr("backend.probe_whoop.urllib.request.urlopen", respond)
    rows = collection("synthetic-token", "cycles", "/developer/v2/cycle", "start", "end", max_pages=100)
    assert [row["id"] for row in rows] == [1, 2]

    monkeypatch.setattr(
        "backend.probe_whoop.urllib.request.urlopen",
        lambda request, timeout: BytesIO(b'{"records":[],"next_token":"same"}'),
    )
    try:
        collection("synthetic-token", "cycles", "/developer/v2/cycle", "start", "end", max_pages=100)
    except ValueError as error:
        assert "cursore ripetuto" in str(error)
    else:
        raise AssertionError("Un cursore ripetuto deve interrompere il probe")
