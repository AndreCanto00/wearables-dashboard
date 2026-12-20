import json
from types import SimpleNamespace

import pytest

from backend.whoop_token_store import SecretManagerWhoopTokenStore, destroy_secret_versions


class Client:
    def __init__(self):
        self.versions = {1: json.dumps({"refresh_token": "synthetic-old"}).encode()}
        self.destroyed = set()

    def access_secret_version(self, *, request):
        version = max(set(self.versions) - self.destroyed)
        return SimpleNamespace(name=f"projects/test/secrets/whoop-refresh-token/versions/{version}",
                               payload=SimpleNamespace(data=self.versions[version]))

    def add_secret_version(self, *, request):
        version = max(self.versions) + 1
        self.versions[version] = request["payload"]["data"]
        return SimpleNamespace(name=f"projects/test/secrets/whoop-refresh-token/versions/{version}")

    def destroy_secret_version(self, *, request):
        self.destroyed.add(int(request["name"].rsplit("/", 1)[1]))


def test_token_rotation_keeps_new_version_and_destroys_old():
    client = Client()
    store = SecretManagerWhoopTokenStore(client, project="test")
    old, token = store.read_latest()
    assert token == "synthetic-old"
    new = store.rotate(old, "synthetic-new")
    assert new.endswith("/2")
    assert client.destroyed == {1}
    assert store.read_latest() == (new, "synthetic-new")
    with pytest.raises(RuntimeError, match="another run"):
        store.rotate(old, "synthetic-third")


def test_destroy_all_versions_skips_already_destroyed():
    from google.cloud.secretmanager_v1.types import SecretVersion

    class Versions:
        def __init__(self):
            self.destroyed = []

        def list_secret_versions(self, *, request):
            assert request["parent"] == "projects/test/secrets/whoop-refresh-token"
            return [SimpleNamespace(name="v1", state=SecretVersion.State.ENABLED),
                    SimpleNamespace(name="v2", state=SecretVersion.State.DISABLED),
                    SimpleNamespace(name="v3", state=SecretVersion.State.DESTROYED)]

        def destroy_secret_version(self, *, request):
            self.destroyed.append(request["name"])

    client = Versions()
    assert destroy_secret_versions(client, project="test", secret="whoop-refresh-token") == 2
    assert client.destroyed == ["v1", "v2"]
