from datetime import datetime, timezone

import pytest

from backend.cloud_sync_whoop import configured_history_start, sync_start


def test_history_start_must_be_configured_with_a_timezone():
    assert configured_history_start("2025-03-03T00:00:00Z") == "2025-03-03T00:00:00+00:00"
    for invalid in (None, "", "2025-03-03T00:00:00", "not-a-date"):
        with pytest.raises(ValueError):
            configured_history_start(invalid)


def test_daily_replay_and_monthly_full_scan():
    history = "2025-03-03T00:00:00Z"
    cursor = "2026-12-19T18:42:00+00:00"
    ordinary = datetime(2026, 12, 20, 9, tzinfo=timezone.utc)
    monthly = datetime(2027, 1, 1, 9, tzinfo=timezone.utc)
    assert sync_start(history, None, ordinary) == "2025-03-03T00:00:00+00:00"
    assert sync_start(history, cursor, ordinary) == "2026-11-19T18:42:00+00:00"
    assert sync_start(history, cursor, monthly) == "2025-03-03T00:00:00+00:00"


def test_replay_never_starts_before_history_and_rejects_future_cursor():
    history = "2026-12-01T00:00:00Z"
    now = datetime(2026, 12, 20, 9, tzinfo=timezone.utc)
    assert sync_start(history, "2026-12-10T09:00:00Z", now) == "2026-12-01T00:00:00+00:00"
    with pytest.raises(ValueError, match="cursor"):
        sync_start(history, "2026-12-21T09:00:00Z", now)
