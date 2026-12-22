"""Versioned WHOOP API snapshots with atomic publication and one-step rollback.

Manifest fields keep their original `whoop_api_candidate*` names so that
existing deployments need no data migration.
"""

import uuid
from datetime import datetime, timezone

from .whoop_api_snapshot import decode_snapshot
from .whoop_api_window import empty_state


class FirestoreWhoopApiStore:
    def __init__(self, client):
        self.client = client
        self.manifest = client.collection("wearables").document("manifest")
        self.snapshots = client.collection("whoop_api_snapshots")

    def read_candidate(self):
        manifest = self.manifest.get()
        if not manifest.exists:
            raise ValueError("Cloud manifest is missing")
        metadata = manifest.to_dict()
        version = metadata.get("whoop_api_candidate_version", 0)
        identifier = metadata.get("whoop_api_candidate")
        if not identifier:
            if version != 0:
                raise ValueError("WHOOP API version has no snapshot")
            return 0, empty_state()
        snapshot = self.snapshots.document(identifier).get()
        if not snapshot.exists:
            raise ValueError("Candidate WHOOP API snapshot is missing")
        data = snapshot.to_dict()
        return version, decode_snapshot(data.get("compressed"), data.get("sha256"))

    def publish_candidate(self, *, expected_version, compressed, checksum):
        from google.cloud import firestore

        state = decode_snapshot(compressed, checksum)
        identifier = uuid.uuid4().hex
        reference = self.snapshots.document(identifier)
        transaction = self.client.transaction()

        @firestore.transactional
        def commit(tx):
            current = self.manifest.get(transaction=tx)
            if not current.exists or current.to_dict().get("whoop_api_candidate_version", 0) != expected_version:
                raise RuntimeError("Concurrent WHOOP API sync: version changed")
            previous = current.to_dict().get("whoop_api_candidate")
            tx.set(reference, {"compressed": compressed, "sha256": checksum,
                               "schema_version": 2, "created_at": datetime.now(timezone.utc)})
            update = {"whoop_api_candidate": identifier,
                      "whoop_api_candidate_version": expected_version + 1,
                      "whoop_api_candidate_cursor": state["cursor_end_utc"],
                      "whoop_api_candidate_last_success": datetime.now(timezone.utc),
                      "whoop_api_active": identifier,
                      "whoop_api_previous": previous}
            tx.set(self.manifest, update, merge=True)

        commit(transaction)
        return {kind: len(rows) for kind, rows in state["records"].items()}

    def record_attempt(self, status, error_category=None):
        """Keep the latest sync outcome; categories never contain provider text."""
        self.manifest.set({"whoop_api_last_attempt": datetime.now(timezone.utc),
                           "whoop_api_status": status,
                           "whoop_api_error_category": error_category}, merge=True)

    def rollback(self, *, expected_version):
        """Serve the previous API snapshot and resume syncing from its cursor.

        The version increases, so a sync that started earlier cannot publish.
        """
        from google.cloud import firestore

        manifest = self.manifest.get()
        previous = manifest.to_dict().get("whoop_api_previous") if manifest.exists else None
        if not previous:
            raise ValueError("No previous WHOOP API snapshot is available")
        snapshot = self.snapshots.document(previous).get()
        if not snapshot.exists:
            raise ValueError("Previous WHOOP API snapshot is missing")
        data = snapshot.to_dict()
        state = decode_snapshot(data.get("compressed"), data.get("sha256"))

        @firestore.transactional
        def commit(tx):
            current = self.manifest.get(transaction=tx).to_dict()
            if (current.get("whoop_api_candidate_version", 0) != expected_version
                    or current.get("whoop_api_previous") != previous):
                raise RuntimeError("WHOOP API state changed during rollback")
            tx.set(self.manifest, {"whoop_api_active": previous,
                                   "whoop_api_candidate": previous,
                                   "whoop_api_previous": None,
                                   "whoop_api_candidate_version": expected_version + 1,
                                   "whoop_api_candidate_cursor": state["cursor_end_utc"],
                                   "whoop_api_rolled_back_at": datetime.now(timezone.utc)}, merge=True)

        commit(self.client.transaction())

    def purge_all(self, *, expected_version):
        """Clear every API pointer before deleting API snapshots."""
        from google.cloud import firestore

        @firestore.transactional
        def clear(tx):
            current = self.manifest.get(transaction=tx)
            if not current.exists or current.to_dict().get("whoop_api_candidate_version", 0) != expected_version:
                raise RuntimeError("WHOOP API state changed during deletion")
            tx.set(self.manifest, {"whoop_api_active": None,
                                   "whoop_api_previous": None,
                                   "whoop_api_candidate": None,
                                   "whoop_api_candidate_version": 0,
                                   "whoop_api_candidate_cursor": None,
                                   "whoop_api_candidate_last_success": None,
                                   "whoop_api_last_attempt": None,
                                   "whoop_api_status": None,
                                   "whoop_api_error_category": None}, merge=True)

        clear(self.client.transaction())
        deleted = 0
        for reference in self.snapshots.list_documents():
            reference.delete()
            deleted += 1
        return deleted
