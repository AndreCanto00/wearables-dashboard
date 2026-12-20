"""Pure WHOOP window validation and state transition; no network or storage."""

from datetime import datetime, timezone

from .whoop_api_identity import COLLECTIONS, merge_by_api_id
from .whoop_api_normalize import normalize_batch


def empty_state():
    return {"cursor_end_utc": None, "records": {kind: {} for kind in COLLECTIONS}}


def _utc(value):
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("WHOOP cursor has no timezone")
    return parsed.astimezone(timezone.utc)


def apply_complete_window(state, raw_batch, *, end_utc, complete):
    """Return a new state only after every collection completed pagination.

    The storage layer must publish this result and its cursor in one transaction.
    """
    if set(complete) != set(COLLECTIONS) or not all(complete.values()):
        raise ValueError("Incomplete WHOOP window")
    end = _utc(end_utc)
    old_cursor = state["cursor_end_utc"]
    if old_cursor is not None and end < _utc(old_cursor):
        raise ValueError("WHOOP cursor moved backward")
    normalized = normalize_batch(raw_batch)
    merged = merge_by_api_id(state["records"], normalized)
    return {"cursor_end_utc": end.isoformat(), "records": merged}
