"""Firestore lease to serialize WHOOP refresh and candidate publication."""

import secrets
from datetime import datetime, timedelta, timezone


class FirestoreWhoopLease:
    def __init__(self, client):
        self.client = client
        self.manifest = client.collection("wearables").document("manifest")

    def acquire(self, *, minutes=15):
        from google.cloud import firestore

        if not 1 <= minutes <= 30:
            raise ValueError("Durata lease WHOOP non valida")
        owner = secrets.token_urlsafe(24)
        now = datetime.now(timezone.utc)
        expires = now + timedelta(minutes=minutes)

        @firestore.transactional
        def claim(tx):
            snapshot = self.manifest.get(transaction=tx)
            if not snapshot.exists:
                raise ValueError("Manifest cloud mancante")
            current = snapshot.to_dict().get("whoop_api_lease_until")
            if current is not None and current > now:
                raise RuntimeError("Sync WHOOP API già in esecuzione")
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
                raise RuntimeError("Lease WHOOP API non più posseduta")
            tx.set(self.manifest, {"whoop_api_lease_owner": None,
                                   "whoop_api_lease_until": None}, merge=True)

        clear(self.client.transaction())
