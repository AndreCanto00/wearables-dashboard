import pytest

from backend.whoop_api_identity import merge_by_api_id
from backend.whoop_api_normalize import normalize_batch, normalize_one


def sample():
    return {
        "cycles": [{"id": 7, "start": "2026-07-10T06:00:00Z", "end": None, "timezone_offset": "+01:00"}],
        "recovery": [{"cycle_id": 7, "sleep_id": "sleep-1", "score_state": "SCORED", "score": {
            "recovery_score": 72, "hrv_rmssd_milli": 54.9, "resting_heart_rate": 51,
        }}],
        "sleeps": [{"id": "sleep-1", "cycle_id": 7, "start": "2026-07-09T22:00:00Z",
                    "end": "2026-07-10T06:00:00Z", "timezone_offset": "+01:00", "nap": False,
                    "score": {"stage_summary": {"total_light_sleep_time_milli": 120000,
                                                "total_slow_wave_sleep_time_milli": 60000,
                                                "total_rem_sleep_time_milli": 60000}}}],
        "workouts": [{"id": "workout-1", "start": "2026-07-10T16:00:00Z",
                      "end": "2026-07-10T17:00:00Z", "timezone_offset": "+01:00",
                      "sport_name": "Strength", "score": {"strain": 10.2}}],
    }


def test_normalized_batch_keeps_utc_instant_and_api_offset_separate():
    normalized = normalize_batch(sample())
    sleep = normalized["sleeps"][0]
    assert sleep["start_utc"] == "2026-07-09T22:00:00+00:00"
    assert sleep["start_local_api"] == "2026-07-09T23:00:00"
    assert sleep["api_offset"] == "+01:00"
    assert sleep["asleep_minutes"] == 4
    assert normalized["recovery"][0]["cycle_api_id"] == "7"
    assert normalized["recovery"][0]["api_id"] == "7"
    assert normalized["recovery"][0]["sleep_api_id"] == "sleep-1"


def test_correction_updates_existing_id_after_normalization():
    state = merge_by_api_id({kind: {} for kind in sample()}, normalize_batch(sample()))
    changed = sample()
    changed["workouts"][0] = {**changed["workouts"][0], "start": "2026-07-10T15:00:00Z", "sport_name": "Gym"}
    updated = merge_by_api_id(state, normalize_batch(changed))
    assert len(updated["workouts"]) == 1
    assert updated["workouts"]["workout-1"]["activity"] == "Gym"
    assert state["workouts"]["workout-1"]["activity"] == "Strength"


def test_invalid_or_unscored_response_does_not_invent_values():
    row = sample()["recovery"][0]
    assert normalize_one("recovery", {**row, "score_state": "PENDING"})["recovery"] is None
    with pytest.raises(ValueError, match="no timezone"):
        normalize_one("workouts", {**sample()["workouts"][0], "start": "2026-07-10T16:00:00"})
