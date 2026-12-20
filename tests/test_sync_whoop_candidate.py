import pytest

from backend.sync_whoop_candidate import sync_candidate
from backend.whoop_api_snapshot import decode_snapshot
from backend.whoop_api_window import empty_state


class Store:
    def __init__(self):
        self.state = empty_state()
        self.published = 0

    def read_candidate(self):
        return self.published, self.state

    def publish_candidate(self, *, expected_version, compressed, checksum):
        assert expected_version == self.published
        self.state = decode_snapshot(compressed, checksum)
        self.published += 1
        return {kind: len(rows) for kind, rows in self.state["records"].items()}


def test_complete_candidate_sync_is_idempotent_by_id():
    store = Store()

    def fetch(token, kind, path, start, end, max_pages):
        assert token == "synthetic-token" and max_pages == 100
        if kind != "workouts":
            return []
        return [{"id": "synthetic-1", "start": "2026-07-10T16:00:00Z",
                 "end": "2026-07-10T17:00:00Z", "timezone_offset": "+01:00",
                 "sport_name": "Running", "score": {"strain": 10}}]

    for _ in range(2):
        sync_candidate("synthetic-token", store, start_utc="2026-01-01T00:00:00Z",
                       end_utc="2026-07-11T00:00:00Z", fetch=fetch)
    assert len(store.state["records"]["workouts"]) == 1


def test_failed_collection_does_not_publish_candidate():
    store = Store()

    def fetch(token, kind, path, start, end, max_pages):
        if kind == "sleeps":
            raise ValueError("synthetic pagination error")
        return []

    with pytest.raises(ValueError, match="pagination"):
        sync_candidate("synthetic-token", store, start_utc="2026-01-01T00:00:00Z",
                       end_utc="2026-07-11T00:00:00Z", fetch=fetch)
    assert store.published == 0
    assert store.state == empty_state()
