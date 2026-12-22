"""The hosted demo must stay synthetic, append-only and available."""

import asyncio
import json
from datetime import date, timedelta
from types import SimpleNamespace

import pytest

from backend.storage import connect
from portfolio_demo import hosted_data, hosted_job, hosted_web
from portfolio_demo.bucket import BucketObject

TODAY = date(2026, 4, 15)  # The window crosses the change to summer time.
DAY = timedelta(days=1)


class MemoryStore:
    def __init__(self):
        self.version, self.content, self.broken = 0, None, False

    def generation(self):
        if self.broken:
            raise OSError("offline")
        return str(self.version) if self.version else None

    def read(self, generation):
        assert generation == str(self.version)
        return self.content

    def write(self, content, *, replaces):
        if replaces != self.generation():
            raise RuntimeError("precondition failed")
        self.version, self.content = self.version + 1, content


def get(path):
    """Call the web app in process and return status, headers and JSON body."""
    scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "GET", "scheme": "http",
             "path": path, "raw_path": path.encode(), "query_string": b"", "root_path": "", "headers": [],
             "client": ("test", 1), "server": ("test", 80)}
    sent = []

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message):
        sent.append(message)

    asyncio.run(hosted_web.app(scope, receive, send))
    headers = {key.decode(): value.decode() for key, value in sent[0]["headers"]}
    return sent[0]["status"], headers, json.loads(b"".join(part.get("body", b"") for part in sent[1:]))


def forecasts(store, tmp_path):
    path = tmp_path / f"copy-{store.version}.duckdb"
    path.write_bytes(store.content)
    with connect(path, read_only=True) as connection:
        return connection.execute("SELECT * FROM hrv_forecasts ORDER BY target_date").fetchall()


def test_a_day_never_changes_when_the_window_moves():
    first, second = hosted_data.records(TODAY)[0], hosted_data.records(TODAY + 7 * DAY)[0]
    later = {row["cycle_id"]: row for row in second["recovery"]}
    shared = [row for row in first["recovery"] if row["cycle_id"] in later]
    assert len(shared) > 150 and all(later[row["cycle_id"]] == row for row in shared)


def test_records_have_runs_gym_and_missing_nights(tmp_path):
    path = tmp_path / "demo.duckdb"
    hosted_data.build(path, TODAY)
    with connect(path, read_only=True) as connection:
        days, nights = connection.execute("SELECT count(*), count(hrv) FROM whoop_cycles").fetchone()
        runs = connection.execute("SELECT count(*) FROM garmin_activities").fetchone()[0]
        wake_hours = connection.execute("SELECT DISTINCT hour(wake_onset) FROM whoop_sleeps").fetchall()
        gym = connection.execute("SELECT count(*) FROM whoop_workouts WHERE activity != 'running'").fetchone()[0]
    assert days >= 182 and 0.85 < nights / days < 0.99 and runs > 50 and gym > 30
    assert wake_hours == [(7,)]


def test_job_adds_one_forecast_a_day_and_keeps_the_old_ones(tmp_path):
    store = MemoryStore()
    assert hosted_job.run(store, TODAY)["target_date"] == str(TODAY + DAY)
    first = forecasts(store, tmp_path)
    assert len(first) == hosted_job.FIRST_RUN_FORECASTS + 1
    assert hosted_job.run(store, TODAY)["status"] == "already_issued"
    assert forecasts(store, tmp_path) == first
    hosted_job.run(store, TODAY + 3 * DAY)
    later = forecasts(store, tmp_path)
    assert later[:-1] == first and later[-1][0] == TODAY + 4 * DAY


def test_two_simultaneous_runs_cannot_overwrite_each_other():
    store = MemoryStore()
    hosted_job.run(store, TODAY)

    class Raced(MemoryStore):
        def read(self, generation):
            content = store.read(generation)
            store.version += 1
            return content
        generation, write = (lambda self: store.generation()), (lambda self, *a, **k: store.write(*a, **k))

    with pytest.raises(RuntimeError, match="precondition"):
        hosted_job.run(Raced(), TODAY + DAY)


def test_web_serves_the_demo_and_survives_a_storage_error(tmp_path, monkeypatch):
    store, clock = MemoryStore(), [0]
    monkeypatch.setenv("WEARABLES_DATABASE", str(tmp_path / "unset.duckdb"))
    monkeypatch.setattr("backend.api.current_day", lambda: TODAY)
    # Other tests load the private entry point onto the same app object. The two never share a deployed process.
    monkeypatch.setattr("backend.cloud_web.model", SimpleNamespace(refresh=lambda: None))
    monkeypatch.setattr(hosted_web, "demo",
                        hosted_web.DemoDatabase(store, tmp_path / "web.duckdb", clock=lambda: clock[0]))
    assert get("/api/weeks")[0] == 503
    hosted_job.run(store, TODAY)
    status, headers, body = get("/api/weeks")
    assert status == 200 and len(body["weeks"]) > 20
    assert "default-src 'self'" in headers["content-security-policy"]
    assert get("/api/forecast")[2]["target_date"] == str(TODAY + DAY)
    hosted_job.run(store, TODAY + DAY)
    clock[0] = 61
    assert get("/api/forecast")[2]["target_date"] == str(TODAY + 2 * DAY)
    store.broken, clock[0] = True, 200
    assert get("/api/forecast")[0] == 200


def test_bucket_writes_only_over_the_version_it_read():
    calls = []

    class Session:
        def get(self, url, *, params, timeout):
            calls.append((url, params))
            return SimpleNamespace(status_code=404)

        def post(self, url, *, params, data, headers, timeout):
            calls.append((url, params))

            def refuse():
                raise RuntimeError("412")
            return SimpleNamespace(raise_for_status=refuse)

    store = BucketObject("demo-data", session=Session())
    assert store.generation() is None
    assert calls[0][0].endswith("/storage/v1/b/demo-data/o/dashboard.duckdb")
    for known, expected in ((None, "0"), ("17", "17")):
        with pytest.raises(RuntimeError, match="412"):
            store.write(b"x", replaces=known)
        assert calls[-1][1]["ifGenerationMatch"] == expected


def test_demo_image_has_no_account_or_sync_code():
    from infra.demo.build import BACKEND
    assert not {name for name in BACKEND if "sync" in name or "cloud" in name or "token" in name or "client" in name}
