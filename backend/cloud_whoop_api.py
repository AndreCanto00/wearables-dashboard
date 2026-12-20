"""Versioned WHOOP API candidate snapshots; no automatic dashboard cutover."""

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
            raise ValueError("Manifest cloud mancante")
        metadata = manifest.to_dict()
        version = metadata.get("whoop_api_candidate_version", 0)
        identifier = metadata.get("whoop_api_candidate")
        if not identifier:
            if version != 0:
                raise ValueError("Versione WHOOP API senza snapshot")
            return 0, empty_state()
        snapshot = self.snapshots.document(identifier).get()
        if not snapshot.exists:
            raise ValueError("Snapshot WHOOP API candidato assente")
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
                raise RuntimeError("Sync WHOOP API concorrente: versione cambiata")
            previous = current.to_dict().get("whoop_api_candidate")
            active = current.to_dict().get("whoop_api_active")
            if active and active != previous:
                raise RuntimeError("Snapshot WHOOP API attivo diverso dal candidato")
            tx.set(reference, {"compressed": compressed, "sha256": checksum,
                               "schema_version": 2, "created_at": datetime.now(timezone.utc)})
            update = {"whoop_api_candidate": identifier,
                      "whoop_api_candidate_version": expected_version + 1,
                      "whoop_api_candidate_cursor": state["cursor_end_utc"],
                      "whoop_api_candidate_last_success": datetime.now(timezone.utc)}
            if active:
                update["whoop_api_active"] = identifier
            tx.set(self.manifest, update, merge=True)

        commit(transaction)
        return {kind: len(rows) for kind, rows in state["records"].items()}

    def activate_candidate(self, *, expected_version):
        """Point the private dashboard at a validated, version-checked candidate."""
        from google.cloud import firestore

        version, state = self.read_candidate()
        if version != expected_version or not state["records"]["cycles"]:
            raise ValueError("Candidato WHOOP API mancante o cambiato")

        @firestore.transactional
        def commit(tx):
            current = self.manifest.get(transaction=tx)
            if not current.exists:
                raise ValueError("Manifest WHOOP mancante")
            data = current.to_dict()
            if (data.get("whoop_api_candidate_version", 0) != expected_version
                    or not data.get("whoop_api_candidate") or not data.get("whoop_active")):
                raise RuntimeError("Candidato WHOOP API cambiato o CSV assente")
            tx.set(self.manifest, {"whoop_api_active": data["whoop_api_candidate"],
                                   "whoop_api_presentation_csv": data["whoop_active"],
                                   "whoop_api_activated_at": datetime.now(timezone.utc)}, merge=True)

        commit(self.client.transaction())

    def rollback_active(self):
        """Restore the CSV view while retaining API candidate data for review."""
        from google.cloud import firestore

        @firestore.transactional
        def commit(tx):
            current = self.manifest.get(transaction=tx)
            if not current.exists or not current.to_dict().get("whoop_active"):
                raise ValueError("Snapshot WHOOP CSV assente")
            tx.set(self.manifest, {"whoop_api_active": None,
                                   "whoop_api_presentation_csv": None}, merge=True)

        commit(self.client.transaction())

    def purge_all(self, *, expected_version):
        """Clear active and candidate API pointers before deleting API snapshots."""
        from google.cloud import firestore

        @firestore.transactional
        def clear(tx):
            current = self.manifest.get(transaction=tx)
            if not current.exists or current.to_dict().get("whoop_api_candidate_version", 0) != expected_version:
                raise RuntimeError("WHOOP API cambiata durante la cancellazione")
            tx.set(self.manifest, {"whoop_api_active": None,
                                   "whoop_api_presentation_csv": None,
                                   "whoop_api_candidate": None,
                                   "whoop_api_candidate_version": 0,
                                   "whoop_api_candidate_cursor": None,
                                   "whoop_api_candidate_last_success": None}, merge=True)

        clear(self.client.transaction())
        deleted = 0
        for reference in self.snapshots.list_documents():
            reference.delete()
            deleted += 1
        return deleted

    def purge_candidate(self, *, expected_version):
        """Clear the candidate pointer, then delete all API snapshot documents."""
        from google.cloud import firestore

        @firestore.transactional
        def clear(tx):
            current = self.manifest.get(transaction=tx)
            if not current.exists or current.to_dict().get("whoop_api_candidate_version", 0) != expected_version:
                raise RuntimeError("WHOOP API cambiata durante la cancellazione")
            if current.to_dict().get("whoop_api_active"):
                raise RuntimeError("Snapshot WHOOP API attivo: cancellazione non sicura")
            tx.set(self.manifest, {"whoop_api_candidate": None,
                                   "whoop_api_candidate_version": 0,
                                   "whoop_api_candidate_cursor": None,
                                   "whoop_api_candidate_last_success": None}, merge=True)

        clear(self.client.transaction())
        deleted = 0
        for reference in self.snapshots.list_documents():
            reference.delete()
            deleted += 1
        return deleted
