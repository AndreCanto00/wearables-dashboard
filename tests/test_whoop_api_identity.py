import pytest

from backend.whoop_api_identity import COLLECTIONS, merge_by_api_id


def empty():
    return {kind: {} for kind in COLLECTIONS}


def batch(*, workouts=()):
    return {kind: list(workouts) if kind == "workouts" else [] for kind in COLLECTIONS}


def test_repeated_window_and_corrected_time_keep_one_api_record():
    first = batch(workouts=[{"api_id": "synthetic-1", "start": "10:00", "activity": "Gym"}])
    state = merge_by_api_id(empty(), first)
    assert merge_by_api_id(state, first) == state
    corrected = batch(workouts=[{"api_id": "synthetic-1", "start": "11:00", "activity": "Strength"}])
    updated = merge_by_api_id(state, corrected)
    assert len(updated["workouts"]) == 1
    assert updated["workouts"]["synthetic-1"]["start"] == "11:00"
    assert state["workouts"]["synthetic-1"]["start"] == "10:00"
    assert merge_by_api_id(updated, batch())["workouts"] == updated["workouts"]


def test_extra_api_record_is_kept_and_invalid_batch_is_atomic():
    state = merge_by_api_id(empty(), batch(workouts=[{"api_id": "synthetic-extra", "start": "09:00"}]))
    with pytest.raises(ValueError, match="[Rr]epeated"):
        merge_by_api_id(state, batch(workouts=[{"api_id": "synthetic-2"}, {"api_id": "synthetic-2"}]))
    assert set(state["workouts"]) == {"synthetic-extra"}
