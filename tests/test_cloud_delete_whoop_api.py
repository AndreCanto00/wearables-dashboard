import json
from types import SimpleNamespace

import pytest

from backend.cloud_delete_whoop_api import delete_candidate, require_scheduler_stopped


def test_delete_requires_stopped_scheduler():
    def enabled(command, **kwargs):
        return SimpleNamespace(stdout=json.dumps([{"name": "projects/test/locations/europe-west1/jobs/wearables-whoop-1000", "state": "ENABLED"}]))
    with pytest.raises(RuntimeError, match="sospeso"):
        require_scheduler_stopped(run=enabled)

    def paused(command, **kwargs):
        return SimpleNamespace(stdout=json.dumps([{"name": "projects/test/locations/europe-west1/jobs/wearables-whoop-1000", "state": "PAUSED"}]))
    require_scheduler_stopped(run=paused)


def test_delete_clears_candidate_before_destroying_credentials():
    events = []

    class Lease:
        def __init__(self, client): pass
        def acquire(self):
            events.append("lease")
            return "owner"
        def release(self, owner):
            events.append("release")

    class Store:
        def __init__(self, client): pass
        def read_candidate(self): return 3, {}
        def purge_all(self, *, expected_version):
            assert expected_version == 3
            events.append("purge")
            return 2

    def destroy(client, *, project, secret):
        events.append(secret)
        return 1

    result = delete_candidate(None, None, lease_class=Lease, store_class=Store, destroy=destroy)
    assert result == {"snapshots_deleted": 2, "secret_versions_destroyed": 2}
    assert events == ["lease", "purge", "whoop-oauth-client", "whoop-refresh-token", "release"]
