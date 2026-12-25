import json
from datetime import date, datetime, timezone
from pathlib import Path

import pytest

from backend.probe_garmin import RETRY_DELAYS, compare_archive, fetch_recent, with_retries
from backend.storage import connect, initialize
from backend.sync_garmin import sync_window

PAGES = json.loads((Path(__file__).parent / "fixtures/garmin_api_pages.json").read_text())


class Client:
    def __init__(self, *, fail_window=None, repeat=False):
        self.fail_window = fail_window
        self.repeat = repeat

    def search_activities(self, *, start, limit, start_date, end_date):
        key = f"{start_date}:{end_date}"
        if key == self.fail_window:
            raise RuntimeError("simulated remote failure")
        pages = PAGES.get(key, [[]])
        return pages[0] if self.repeat else pages[start // limit] if start // limit < len(pages) else []


def db_with_archive(path):
    with connect(path) as db:
        initialize(db)
        db.execute("INSERT INTO garmin_activities VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                   [1001, "running", "RUNNING", datetime(2026, 12, 10, 9),
                    datetime(2026, 12, 10, 8, tzinfo=timezone.utc), 1500, 5000, 145])


def snapshot(path):
    with connect(path) as db:
        return (db.execute("SELECT activity_id, distance_meters FROM garmin_activities ORDER BY activity_id").fetchall(),
                db.execute("SELECT cursor_date, version FROM garmin_sync_state").fetchall())


def test_probe_compares_ids_units_and_times(tmp_path):
    path = tmp_path / "sample.duckdb"
    db_with_archive(path)
    with connect(path, read_only=True) as db:
        result = compare_archive({1001: PAGES["2026-12-10:2026-12-12"][0][0]}, db)
    assert result["matching_ids"] == 1
    assert result["distance"]["matches_by_unit"]["meters"] == 1
    assert result["duration"]["matches_by_unit"]["seconds"] == 1
    assert result["time"] == {"comparable_pairs": 1, "utc_matches": 1, "local_matches": 1, "rome_matches": 1}


def test_sync_upsert_resume_and_rollback(tmp_path):
    path = tmp_path / "sample.duckdb"
    db_with_archive(path)
    before = snapshot(path)
    with pytest.raises(RuntimeError):
        sync_window(Client(fail_window="2026-12-13:2026-12-15"), path,
                    end=date(2026, 12, 15), overlap_days=0, window_days=3)
    assert snapshot(path) == before
    result = sync_window(Client(), path, end=date(2026, 12, 15), overlap_days=0, window_days=3)
    assert result["windows"] == 2
    assert snapshot(path) == ([(1001, 5000.0), (1002, 7000.0), (1003, 3000.0), (1004, None)],
                              [(date(2026, 12, 15), 1)])
    sync_window(Client(), path, end=date(2026, 12, 15), overlap_days=7)
    assert snapshot(path)[0] == [(1001, 5000.0), (1002, 7000.0), (1003, 3000.0), (1004, None)]
    updated = json.loads(json.dumps(PAGES))
    updated["2026-12-10:2026-12-12"][0][0]["distance"] = 5100.0
    def fetch_updated(client, start, end):
        if start == date(2026, 12, 9) and end == date(2026, 12, 15):
            return {1001: updated["2026-12-10:2026-12-12"][0][0]}
        return {}
    sync_window(Client(), path, end=date(2026, 12, 15), overlap_days=7, fetch=fetch_updated)
    assert snapshot(path)[0][0] == (1001, 5100.0)


def test_repeated_page_rejected():
    with pytest.raises(ValueError, match="[Rr]epeated"):
        fetch_recent(Client(repeat=True), date(2026, 12, 10), date(2026, 12, 12))


def test_retry_transient_and_reject_expired_key():
    class HttpFailure(Exception):
        def __init__(self, status):
            self.status_code = status
            self.retry_after = 3

    class Flaky(Client):
        calls = 0
        status = 429

        def search_activities(self, **kwargs):
            self.calls += 1
            if self.calls == 1:
                raise HttpFailure(self.status)
            return super().search_activities(**kwargs)

    client = Flaky()
    sleeps = []
    assert len(fetch_recent(client, date(2026, 12, 10), date(2026, 12, 12), sleep=sleeps.append)) == 3
    assert sleeps == [3]
    client = Flaky()
    client.status = 503
    assert len(fetch_recent(client, date(2026, 12, 10), date(2026, 12, 12), sleep=sleeps.append)) == 3
    client = Flaky()
    client.status = 401
    with pytest.raises(HttpFailure):
        fetch_recent(client, date(2026, 12, 10), date(2026, 12, 12), sleep=sleeps.append)
    assert client.calls == 1


def test_dropped_connections_are_retried_for_over_a_minute_then_raised():
    class InvalidContent(OSError, ValueError):
        pass

    def failing(error):
        def call():
            calls.append(error)
            raise error
        return call

    calls, sleeps = [], []
    with pytest.raises(TimeoutError):
        with_retries(failing(TimeoutError()), sleep=sleeps.append)
    assert sleeps == list(RETRY_DELAYS) and sum(sleeps) > 60
    assert len(calls) == len(RETRY_DELAYS) + 1
    calls.clear()
    with pytest.raises(InvalidContent):
        with_retries(failing(InvalidContent()), sleep=sleeps.append)
    assert len(calls) == 1


def test_skipped_days_are_read_in_bounded_windows(tmp_path):
    path = tmp_path / "sample.duckdb"
    db_with_archive(path)
    seen = []

    def empty_fetch(client, start, end):
        seen.append((start, end))
        return {}

    result = sync_window(Client(), path, end=date(2027, 1, 10), overlap_days=0,
                         window_days=10, fetch=empty_fetch)
    assert result["windows"] == 4
    assert seen[0] == (date(2026, 12, 10), date(2026, 12, 19))
    assert seen[-1] == (date(2027, 1, 9), date(2027, 1, 10))
    assert snapshot(path)[1] == [(date(2027, 1, 10), 1)]


def test_concurrent_cursor_change_rejected(tmp_path):
    path = tmp_path / "sample.duckdb"
    db_with_archive(path)

    def competing_fetch(client, start, end):
        with connect(path) as db:
            db.execute("INSERT INTO garmin_sync_state VALUES ('garmin', ?, ?, 1)",
                       [date(2026, 12, 12), datetime.now(timezone.utc)])
        return {1002: PAGES["2026-12-10:2026-12-12"][0][1]}

    with pytest.raises(RuntimeError, match="Concurrent"):
        sync_window(Client(), path, end=date(2026, 12, 12), overlap_days=0, fetch=competing_fetch)
    assert snapshot(path) == ([(1001, 5000.0)], [(date(2026, 12, 12), 1)])
