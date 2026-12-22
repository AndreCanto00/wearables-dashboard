import hashlib
from datetime import datetime

import pytest

from backend import cloud_web
from backend.read_model import build_database
from backend.storage import connect
from backend.whoop_api_identity import COLLECTIONS
from backend.whoop_api_projection import parse_travel, project_api_to_dashboard
from backend.whoop_api_window import apply_complete_window, empty_state


def whoop_state(day="2026-07-01", offset="+01:00"):
    """One cycle, night and workout; the API offset lags the Rome summer clock."""
    raw = {
        "cycles": [{"id": 1, "start": f"{day}T06:00:00Z", "end": None, "timezone_offset": offset}],
        "sleeps": [{"id": "sleep", "cycle_id": 1, "start": f"{day}T00:00:00Z", "end": f"{day}T06:00:00Z",
                    "timezone_offset": offset, "nap": False,
                    "score": {"stage_summary": {"total_light_sleep_time_milli": 21_000_000}}}],
        "recovery": [{"cycle_id": 1, "sleep_id": "sleep", "score_state": "SCORED", "score": {
            "recovery_score": 78, "hrv_rmssd_milli": 52.9, "resting_heart_rate": 51}}],
        "workouts": [{"id": "gym", "start": f"{day}T16:00:00Z", "end": f"{day}T17:00:00Z",
                      "timezone_offset": offset, "sport_name": "weightlifting", "score": {"strain": 12}}],
    }
    return apply_complete_window(empty_state(), raw, end_utc="2026-12-01T00:00:00Z",
                                 complete={kind: True for kind in COLLECTIONS})


def test_read_model_uses_api_values_and_rome_time(tmp_path):
    path = tmp_path / "model.duckdb"
    build_database(path, [], whoop_state())
    with connect(path, read_only=True) as db:
        assert db.execute("SELECT cycle_start, cycle_timezone, recovery, hrv FROM whoop_cycles").fetchone() == (
            datetime(2026, 7, 1, 8), "UTC+02:00", 78, 52.9)
        assert db.execute("SELECT sleep_onset, wake_onset, asleep_minutes FROM whoop_sleeps").fetchone() == (
            datetime(2026, 7, 1, 2), datetime(2026, 7, 1, 8), 350)
        assert db.execute("SELECT workout_start, activity FROM whoop_workouts").fetchone() == (
            datetime(2026, 7, 1, 18), "weightlifting")


def test_read_model_without_whoop_keeps_garmin_usable(tmp_path):
    path = tmp_path / "empty.duckdb"
    build_database(path, [])
    with connect(path, read_only=True) as db:
        assert db.execute("SELECT count(*) FROM whoop_cycles").fetchone()[0] == 0


LONDON = '{"from": "2026-07-01T10:00:00Z", "to": "2026-07-03T10:00:00Z", "timezone": "Europe/London"}'


def test_travel_period_starts_and_ends_within_a_day():
    travel = parse_travel(f"[{LONDON}]")
    tables = project_api_to_dashboard(whoop_state(), travel)
    assert tables["sleeps"][0][3] == datetime(2026, 7, 1, 8)  # Woke up in Rome, then travelled.
    assert tables["workouts"][0][2] == datetime(2026, 7, 1, 17)
    assert project_api_to_dashboard(whoop_state("2026-07-03"), travel)["workouts"][0][2] == datetime(2026, 7, 3, 18)
    assert parse_travel(None) == parse_travel("") == ()


@pytest.mark.parametrize("periods", [
    '[{"from": "2026-07-03T00:00:00Z", "to": "2026-07-01T00:00:00Z", "timezone": "Europe/London"}]',
    f'[{LONDON}, {{"from": "2026-07-03T09:00:00Z", "to": "2026-07-05T00:00:00Z", "timezone": "Europe/Paris"}}]',
    '[{"from": "2026-07-01", "to": "2026-07-03", "timezone": "Europe/London"}]',
])
def test_travel_rejects_reversed_overlapping_or_zoneless_periods(periods):
    with pytest.raises(ValueError, match="[Tt]ravel"):
        parse_travel(periods)


class Client:
    def __init__(self, data):
        self.data, self.reads = data, []

    def collection(self, kind):
        client = self

        class Reference:
            def __init__(self, name):
                self.name = name

            def get(self):
                client.reads.append((kind, self.name))
                value = client.data.get((kind, self.name))
                return type("Document", (), {"exists": value is not None, "to_dict": lambda _: value})()

        return type("Collection", (), {"document": lambda _, name: Reference(name)})()


def test_refresh_ignores_stored_csv_and_rebuilds_when_the_garmin_cursor_moves(tmp_path, monkeypatch):
    manifest = {"garmin_active": "garmin", "garmin_cursor": "2026-12-20", "whoop_active": "old-csv",
                "whoop_api_active": "api", "whoop_api_presentation_csv": "old-csv"}
    client = Client({
        ("wearables", "manifest"): manifest,
        ("garmin_snapshots", "garmin"): {"compressed": b"g", "sha256": hashlib.sha256(b"g").hexdigest()},
        ("whoop_api_snapshots", "api"): {"compressed": b"a", "sha256": "unused"},
    })
    cursors = []

    def build(path, *_args, garmin_cursor, **_kwargs):
        cursors.append(garmin_cursor)
        path.write_bytes(b"synthetic-model")

    monkeypatch.setattr(cloud_web, "decode_rows", lambda _blob: [])
    monkeypatch.setattr(cloud_web, "decode_snapshot", lambda *_args: empty_state())
    monkeypatch.setattr(cloud_web, "build_database", build)
    model = cloud_web.CloudReadModel(client, tmp_path / "read.duckdb")
    model.refresh()
    manifest["whoop_active"] = "another-csv"
    model.refresh()
    assert cursors == ["2026-12-20"]
    manifest["garmin_cursor"] = "2026-12-21"
    model.refresh()
    assert cursors == ["2026-12-20", "2026-12-21"]
    assert not any(kind == "whoop_snapshots" for kind, _ in client.reads)
