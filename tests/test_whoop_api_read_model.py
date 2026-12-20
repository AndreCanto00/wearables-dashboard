import duckdb

from backend.whoop_api_identity import COLLECTIONS
from backend.whoop_api_window import apply_complete_window, empty_state
from backend.whoop_api_read_model import materialize_api_snapshot


def sample():
    return {
        "cycles": [{"id": 7, "start": "2026-07-10T06:00:00Z", "end": None, "timezone_offset": "+01:00"}],
        "recovery": [{"cycle_id": 7, "sleep_id": "sleep-1", "score_state": "SCORED", "score": {
            "recovery_score": 72, "hrv_rmssd_milli": 54.9, "resting_heart_rate": 51}}],
        "sleeps": [{"id": "sleep-1", "cycle_id": 7, "start": "2026-07-09T22:00:00Z",
                    "end": "2026-07-10T06:00:00Z", "timezone_offset": "+01:00", "nap": False}],
        "workouts": [{"id": "workout-1", "start": "2026-07-10T16:00:00Z", "end": "2026-07-10T17:00:00Z",
                      "timezone_offset": "+01:00", "sport_name": "Weightlifting", "score": {"strain": 10}}],
    }


def test_api_read_model_keeps_ids_utc_and_raw_offset_separate():
    state = apply_complete_window(empty_state(), sample(), end_utc="2026-07-11T00:00:00Z",
                                  complete={kind: True for kind in COLLECTIONS})
    with duckdb.connect(":memory:") as db:
        materialize_api_snapshot(db, state)
        assert db.execute("select count(*) from whoop_api_workouts").fetchone()[0] == 1
        assert db.execute("select api_id, api_offset, start_local_api from whoop_api_sleeps").fetchone()[:2] == ("sleep-1", "+01:00")
        assert db.execute("select sleep_api_id from whoop_api_recovery").fetchone()[0] == "sleep-1"


def test_corrected_api_record_materializes_once():
    first = apply_complete_window(empty_state(), sample(), end_utc="2026-07-11T00:00:00Z",
                                  complete={kind: True for kind in COLLECTIONS})
    changed = sample()
    changed["workouts"][0] = {**changed["workouts"][0], "start": "2026-07-10T15:00:00Z"}
    state = apply_complete_window(first, changed, end_utc="2026-07-12T00:00:00Z",
                                  complete={kind: True for kind in COLLECTIONS})
    with duckdb.connect(":memory:") as db:
        materialize_api_snapshot(db, state)
        assert db.execute("select count(*), min(api_id) from whoop_api_workouts").fetchone() == (1, "workout-1")
