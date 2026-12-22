import pytest

from backend.cloud_whoop_api import FirestoreWhoopApiStore
from backend.whoop_api_snapshot import encode_snapshot
from backend.whoop_api_window import empty_state


class Document:
    def __init__(self, data):
        self.data = data
        self.exists = data is not None

    def to_dict(self):
        return self.data


class Reference:
    def __init__(self, data, kind, name):
        self.data, self.kind, self.name = data, kind, name

    def get(self, transaction=None):
        return Document(self.data.get((self.kind, self.name)))

    def delete(self):
        self.data.pop((self.kind, self.name), None)


class Collection:
    def __init__(self, data, kind):
        self.data, self.kind = data, kind

    def document(self, name):
        return Reference(self.data, self.kind, name)

    def list_documents(self):
        return [Reference(self.data, kind, name) for kind, name in list(self.data)
                if kind == self.kind]


class Transaction:
    def set(self, reference, value, merge=False):
        key = (reference.kind, reference.name)
        self.data[key] = {**self.data.get(key, {}), **value} if merge else value

    def __init__(self, data):
        self.data = data


class Client:
    def __init__(self):
        self.data = {("wearables", "manifest"): {"garmin_active": "synthetic-garmin"}}

    def collection(self, kind):
        return Collection(self.data, kind)

    def transaction(self):
        return Transaction(self.data)


def snapshot_with_cycles(*names):
    state = empty_state()
    for name in names:
        state["records"]["cycles"][name] = {
            "api_id": name, "start_utc": "2026-07-01T06:00:00+00:00",
            "end_utc": None, "api_offset": "+02:00",
            "start_local_api": "2026-07-01T08:00:00", "end_local_api": None,
        }
    return encode_snapshot(state)


@pytest.fixture
def client(monkeypatch):
    from google.cloud import firestore
    monkeypatch.setattr(firestore, "transactional", lambda function: function)
    return Client()


def test_publication_is_active_at_once_and_rejects_a_stale_version(client):
    store = FirestoreWhoopApiStore(client)
    assert store.read_candidate() == (0, empty_state())
    blob, checksum = snapshot_with_cycles("one")
    assert store.publish_candidate(expected_version=0, compressed=blob, checksum=checksum)["cycles"] == 1
    manifest = client.data[("wearables", "manifest")]
    assert manifest["whoop_api_active"] == manifest["whoop_api_candidate"]
    assert manifest["garmin_active"] == "synthetic-garmin"
    before = dict(client.data)
    with pytest.raises(RuntimeError, match="Concurrent"):
        store.publish_candidate(expected_version=0, compressed=blob, checksum=checksum)
    assert client.data == before


def test_rollback_restores_previous_snapshot_and_blocks_older_sync(client):
    store = FirestoreWhoopApiStore(client)
    with pytest.raises(ValueError, match="No previous"):
        store.rollback(expected_version=0)
    for version, names in enumerate((("one",), ("one", "two"))):
        blob, checksum = snapshot_with_cycles(*names)
        store.publish_candidate(expected_version=version, compressed=blob, checksum=checksum)
    with pytest.raises(RuntimeError, match="changed during rollback"):
        store.rollback(expected_version=1)
    store.rollback(expected_version=2)
    version, state = store.read_candidate()
    assert version == 3 and set(state["records"]["cycles"]) == {"one"}
    manifest = client.data[("wearables", "manifest")]
    assert manifest["whoop_api_active"] == manifest["whoop_api_candidate"]
    with pytest.raises(RuntimeError, match="Concurrent"):
        store.publish_candidate(expected_version=2, compressed=blob, checksum=checksum)
    with pytest.raises(ValueError, match="No previous"):
        store.rollback(expected_version=3)


def test_purge_clears_pointers_and_snapshots(client):
    store = FirestoreWhoopApiStore(client)
    for version in range(2):
        blob, checksum = snapshot_with_cycles("one")
        store.publish_candidate(expected_version=version, compressed=blob, checksum=checksum)
    assert store.purge_all(expected_version=2) == 2
    manifest = client.data[("wearables", "manifest")]
    assert all(manifest[f"whoop_api_{name}"] is None for name in ("active", "previous", "candidate"))
    assert store.read_candidate() == (0, empty_state())
