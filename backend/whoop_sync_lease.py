"""Firestore lease to serialize WHOOP refresh and candidate publication."""

import secrets
from datetime import datetime, timedelta, timezone


class WhoopSyncBusy(RuntimeError):
    category = "already_running"


class FirestoreWhoopLease:
    def __init__(self, client):
        self.client = client
        self.manifest = client.collection("wearables").document("manifest")

    def acquire(self, *, minutes=15):
        from google.cloud import firestore

        if not 1 <= minutes <= 30:
            raise ValueError("Invalid WHOOP lease duration")
        owner = secrets.token_urlsafe(24)
        now = datetime.now(timezone.utc)
        expires = now + timedelta(minutes=minutes)

        @firestore.transactional
        def claim(tx):
            snapshot = self.manifest.get(transaction=tx)
            if not snapshot.exists:
                raise ValueError("Cloud manifest is missing")
            current = snapshot.to_dict().get("whoop_api_lease_until")
            if current is not None and current > now:
                raise WhoopSyncBusy("WHOOP API sync is already running")
            tx.set(self.manifest, {"whoop_api_lease_owner": owner,
                                   "whoop_api_lease_until": expires}, merge=True)

        claim(self.client.transaction())
        return owner

    def release(self, owner):
        from google.cloud import firestore

        @firestore.transactional
        def clear(tx):
            snapshot = self.manifest.get(transaction=tx)
            if not snapshot.exists or snapshot.to_dict().get("whoop_api_lease_owner") != owner:
                raise RuntimeError("WHOOP API lease is no longer owned")
            tx.set(self.manifest, {"whoop_api_lease_owner": None,
                                   "whoop_api_lease_until": None}, merge=True)

        clear(self.client.transaction())
