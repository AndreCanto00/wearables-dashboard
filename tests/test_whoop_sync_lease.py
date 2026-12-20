import pytest

from backend.whoop_sync_lease import FirestoreWhoopLease


class Reference:
    def __init__(self, data):
        self.data = data

    def get(self, transaction=None):
        return self

    @property
    def exists(self):
        return True

    def to_dict(self):
        return dict(self.data)


class Transaction:
    def set(self, reference, value, merge=False):
        reference.data.update(value)


class Client:
    def __init__(self):
        self.reference = Reference({})

    def collection(self, name):
        return self

    def document(self, name):
        return self.reference

    def transaction(self):
        return Transaction()


def test_lease_rejects_overlap_and_stale_release(monkeypatch):
    from google.cloud import firestore
    monkeypatch.setattr(firestore, "transactional", lambda function: function)
    lease = FirestoreWhoopLease(Client())
    owner = lease.acquire()
    with pytest.raises(RuntimeError, match="già in esecuzione"):
        lease.acquire()
    with pytest.raises(RuntimeError, match="non più posseduta"):
        lease.release("different-owner")
    lease.release(owner)
    assert lease.acquire() != owner
