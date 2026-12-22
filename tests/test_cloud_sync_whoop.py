import json
from datetime import datetime, timezone

import pytest

from backend import cloud_sync_whoop
from backend.cloud_sync_whoop import configured_history_start, sync_start
from backend.whoop_client import WhoopError
from backend.whoop_sync_lease import WhoopSyncBusy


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


@pytest.fixture
def job(monkeypatch):
    """Run the real job entry point with every external service replaced."""
    from google.cloud import firestore, secretmanager

    steps, attempts = {}, []

    def step(name, value=None):
        def call(*_args, **_kwargs):
            if name in steps:
                raise steps[name]
            return value
        return call

    class Lease:
        def __init__(self, _client):
            pass
        acquire, release = staticmethod(step("lease", "owner")), staticmethod(step("release"))

    class Tokens:
        def __init__(self, *_args, **_kwargs):
            pass
        read_latest, rotate = staticmethod(step("read_token", ("v1", "old-token"))), staticmethod(step("save_token"))

    class Store:
        def __init__(self, _client):
            pass
        read_candidate = staticmethod(step("read_state", (1, {"cursor_end_utc": None})))

        def record_attempt(self, status, category=None):
            step("record")()
            attempts.append((status, category))

    monkeypatch.setattr(firestore, "Client", lambda **_: object())
    monkeypatch.setattr(secretmanager, "SecretManagerServiceClient", lambda: object())
    monkeypatch.setattr(cloud_sync_whoop, "PROJECT", "test-project")
    monkeypatch.setattr(cloud_sync_whoop, "FirestoreWhoopLease", Lease)
    monkeypatch.setattr(cloud_sync_whoop, "SecretManagerWhoopTokenStore", Tokens)
    monkeypatch.setattr(cloud_sync_whoop, "FirestoreWhoopApiStore", Store)
    monkeypatch.setattr(cloud_sync_whoop, "refresh_tokens",
                        step("refresh", {"access_token": "access", "refresh_token": "new-token"}))
    monkeypatch.setattr(cloud_sync_whoop, "sync_candidate", step("sync", {"read": {}, "stored": {}}))
    monkeypatch.setenv("WHOOP_HISTORY_START", "2025-03-03T00:00:00Z")
    monkeypatch.setenv("WHOOP_OAUTH_CLIENT", '{"client_id": "id", "client_secret": "secret-value"}')
    return steps, attempts


@pytest.mark.parametrize(("stage", "error", "category"), [
    ("refresh", WhoopError("x", "authorization"), "authorization"),
    ("sync", WhoopError("x", "rate_limit"), "rate_limit"),
    ("save_token", RuntimeError("new-token"), "token_storage"),
    ("read_token", ValueError("old-token"), "token_storage"),
    ("sync", ValueError("private value"), "validation_or_storage"),
])
def test_failed_sync_reports_its_category_without_private_text(job, capsys, stage, error, category):
    steps, attempts = job
    steps[stage] = error
    with pytest.raises(SystemExit) as stopped:
        cloud_sync_whoop.main()
    output = capsys.readouterr().out
    line = json.loads(output)
    assert stopped.value.code == 1
    assert (line["severity"], line["error_category"], line["stage"]) == ("ERROR", category, stage)
    assert attempts == [("running", None), ("failed", category)]
    assert not any(text in output for text in ("private", "secret-value", "old-token", "new-token"))


def test_busy_or_misconfigured_job_does_not_overwrite_the_saved_status(job, monkeypatch, capsys):
    steps, attempts = job
    steps["lease"] = WhoopSyncBusy("busy")
    with pytest.raises(SystemExit):
        cloud_sync_whoop.main()
    assert json.loads(capsys.readouterr().out)["error_category"] == "already_running"
    monkeypatch.delenv("WHOOP_OAUTH_CLIENT")
    with pytest.raises(SystemExit):
        cloud_sync_whoop.main()
    assert json.loads(capsys.readouterr().out)["error_category"] == "configuration"
    assert attempts == []


def test_successful_sync_survives_a_status_write_error(job, capsys):
    steps, attempts = job
    cloud_sync_whoop.main()
    assert attempts == [("running", None), ("ok", None)]
    steps["record"] = OSError("offline")
    capsys.readouterr()
    cloud_sync_whoop.main()
    assert json.loads(capsys.readouterr().out.splitlines()[-1])["status"] == "ok"
