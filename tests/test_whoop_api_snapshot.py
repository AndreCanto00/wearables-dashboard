import gzip

import pytest

from backend.whoop_api_identity import COLLECTIONS
from backend.whoop_api_snapshot import decode_snapshot, encode_snapshot
from backend.whoop_api_window import apply_complete_window, empty_state


def test_snapshot_is_deterministic_and_contains_only_normalized_fields():
    raw = {kind: [] for kind in COLLECTIONS}
    raw["workouts"] = [{"id": "synthetic-1", "user_id": 999, "start": "2026-07-10T16:00:00Z",
                        "end": "2026-07-10T17:00:00Z", "timezone_offset": "+02:00",
                        "sport_name": "Running", "score": {"strain": 10}}]
    state = apply_complete_window(empty_state(), raw, end_utc="2026-07-11T00:00:00Z",
                                  complete={kind: True for kind in COLLECTIONS})
    blob, checksum = encode_snapshot(state)
    assert encode_snapshot(state) == (blob, checksum)
    assert decode_snapshot(blob, checksum) == state
    assert b"user_id" not in gzip.decompress(blob)


def test_snapshot_rejects_unexpected_fields_and_bad_checksum():
    state = empty_state()
    state["records"]["recovery"]["7"] = {"api_id": "7", "token": "synthetic-secret"}
    with pytest.raises(ValueError, match="fields"):
        encode_snapshot(state)
    blob, _ = encode_snapshot(empty_state())
    with pytest.raises(ValueError, match="checksum"):
        decode_snapshot(blob, "wrong")
