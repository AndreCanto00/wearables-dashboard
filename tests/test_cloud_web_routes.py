"""Cloud status reads must not wait for the private DuckDB read model."""

import asyncio
from types import SimpleNamespace

import pytest

from backend import api, cloud_web


def test_cloud_project_requires_explicit_destination(monkeypatch):
    monkeypatch.delenv("WEARABLES_GCP_PROJECT", raising=False)
    with pytest.raises(KeyError, match="WEARABLES_GCP_PROJECT"):
        api.cloud_project()
    monkeypatch.setenv("WEARABLES_GCP_PROJECT", "test-project")
    assert api.cloud_project() == "test-project"


def test_source_status_skips_read_model_refresh(monkeypatch):
    calls = []

    class Model:
        def refresh(self):
            calls.append("refresh")

    monkeypatch.setattr(cloud_web, "model", Model())

    async def request(path):
        value = SimpleNamespace(url=SimpleNamespace(path=path))

        async def next_handler(_):
            return "ok"

        return await cloud_web.refresh_private_read_model(value, next_handler)

    assert asyncio.run(request("/api/source-status")) == "ok"
    assert calls == []
    assert asyncio.run(request("/api/weeks")) == "ok"
    assert calls == ["refresh"]


def test_whoop_upload_route_no_longer_exists():
    assert not any("import" in getattr(route, "path", "") for route in api.app.routes)
