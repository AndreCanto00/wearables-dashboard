import pytest

from backend.whoop_api_identity import COLLECTIONS
from backend.whoop_api_window import apply_complete_window, empty_state


def batch(*, workouts=()):
    return {kind: list(workouts) if kind == "workouts" else [] for kind in COLLECTIONS}


def workout(identifier, start="2026-07-10T16:00:00Z"):
    return {"id": identifier, "start": start, "end": "2026-07-10T17:00:00Z",
            "timezone_offset": "+02:00", "sport_name": "Running", "score": {"strain": 10}}


def complete():
    return {kind: True for kind in COLLECTIONS}


def test_window_rerun_and_correction_update_by_id():
    first = apply_complete_window(empty_state(), batch(workouts=[workout("synthetic-1")]),
                                  end_utc="2026-07-11T00:00:00Z", complete=complete())
    assert apply_complete_window(first, batch(workouts=[workout("synthetic-1")]),
                                 end_utc="2026-07-11T00:00:00Z", complete=complete()) == first
    updated = apply_complete_window(first, batch(workouts=[workout("synthetic-1", "2026-07-10T15:00:00Z")]),
                                    end_utc="2026-07-12T00:00:00Z", complete=complete())
    assert len(updated["records"]["workouts"]) == 1
    assert updated["records"]["workouts"]["synthetic-1"]["start_utc"] == "2026-07-10T15:00:00+00:00"
    assert first["records"]["workouts"]["synthetic-1"]["start_utc"] == "2026-07-10T16:00:00+00:00"


def test_incomplete_or_invalid_window_leaves_previous_state_available():
    state = apply_complete_window(empty_state(), batch(workouts=[workout("synthetic-1")]),
                                  end_utc="2026-07-11T00:00:00Z", complete=complete())
    flags = {**complete(), "sleeps": False}
    with pytest.raises(ValueError, match="Incomplete"):
        apply_complete_window(state, batch(workouts=[workout("synthetic-2")]),
                              end_utc="2026-07-12T00:00:00Z", complete=flags)
    with pytest.raises(ValueError, match="[Rr]epeated"):
        apply_complete_window(state, batch(workouts=[workout("synthetic-2"), workout("synthetic-2")]),
                              end_utc="2026-07-12T00:00:00Z", complete=complete())
    assert state["cursor_end_utc"] == "2026-07-11T00:00:00+00:00"
    assert set(state["records"]["workouts"]) == {"synthetic-1"}


def test_cursor_cannot_move_backward():
    with pytest.raises(ValueError, match="moved backward"):
        apply_complete_window({**empty_state(), "cursor_end_utc": "2026-07-12T00:00:00Z"}, batch(),
                              end_utc="2026-07-11T00:00:00Z", complete=complete())
