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


def test_candidate_publication_keeps_csv_pointer_and_rejects_stale_version(monkeypatch):
    from google.cloud import firestore
    monkeypatch.setattr(firestore, "transactional", lambda function: function)
    client = Client()
    store = FirestoreWhoopApiStore(client)
    assert store.read_candidate()[0] == 0
    blob, checksum = encode_snapshot(empty_state())
    assert store.publish_candidate(expected_version=0, compressed=blob, checksum=checksum)["workouts"] == 0
    version, state = store.read_candidate()
    assert version == 1 and state == empty_state()
    assert client.data[("wearables", "manifest")]["garmin_active"] == "synthetic-garmin"
    before = len(client.data)
    with pytest.raises(RuntimeError, match="concorrente"):
        store.publish_candidate(expected_version=0, compressed=blob, checksum=checksum)
    assert len(client.data) == before
    assert store.purge_candidate(expected_version=1) == 1
    assert store.read_candidate()[0] == 0
    assert client.data[("wearables", "manifest")]["garmin_active"] == "synthetic-garmin"


def test_activation_followup_sync_rollback_and_active_deletion(monkeypatch):
    from google.cloud import firestore
    monkeypatch.setattr(firestore, "transactional", lambda function: function)
    client = Client()
    client.data[("wearables", "manifest")]["whoop_active"] = "synthetic-csv"
    store = FirestoreWhoopApiStore(client)
    state = empty_state()
    state["records"]["cycles"]["synthetic-cycle"] = {
        "api_id": "synthetic-cycle", "start_utc": "2026-07-01T06:00:00+00:00",
        "end_utc": None, "api_offset": "+02:00",
        "start_local_api": "2026-07-01T08:00:00", "end_local_api": None,
    }
    blob, checksum = encode_snapshot(state)
    store.publish_candidate(expected_version=0, compressed=blob, checksum=checksum)
    first = client.data[("wearables", "manifest")]["whoop_api_candidate"]
    with pytest.raises(ValueError, match="cambiato"):
        store.activate_candidate(expected_version=0)
    store.activate_candidate(expected_version=1)
    assert client.data[("wearables", "manifest")]["whoop_api_active"] == first
    assert client.data[("wearables", "manifest")]["whoop_api_presentation_csv"] == "synthetic-csv"
    store.publish_candidate(expected_version=1, compressed=blob, checksum=checksum)
    assert client.data[("wearables", "manifest")]["whoop_api_active"] == (
        client.data[("wearables", "manifest")]["whoop_api_candidate"])
    store.rollback_active()
    assert client.data[("wearables", "manifest")]["whoop_api_active"] is None
    assert client.data[("wearables", "manifest")]["whoop_api_presentation_csv"] is None
    store.activate_candidate(expected_version=2)
    assert store.purge_all(expected_version=2) == 2
    manifest = client.data[("wearables", "manifest")]
    assert manifest["whoop_api_active"] is None
    assert manifest["whoop_api_presentation_csv"] is None
    assert manifest["whoop_api_candidate"] is None
    assert manifest["whoop_active"] == "synthetic-csv"
