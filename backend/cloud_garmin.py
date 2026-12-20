"""Prepare and atomically publish a normalized Garmin snapshot in Firestore."""

import hashlib
import uuid
from datetime import datetime, timedelta, timezone

from .probe_garmin import fetch_recent
from .snapshot_garmin import decode_rows, encode_rows
from .sync_garmin import decode_api_activity


def sync_cloud(client, store, *, end, overlap_days=7, window_days=30, fetch=fetch_recent):
    if overlap_days < 0 or not 1 <= window_days <= 90:
        raise ValueError("Finestra o sovrapposizione non valida")
    version, cursor, existing = store.read()
    if cursor is None:
        raise ValueError("Snapshot Garmin iniziale mancante")
    start = cursor - timedelta(days=overlap_days - 1)
    if start > end:
        start = end - timedelta(days=overlap_days)
    batch = {}
    windows = 0
    while start <= end:
        finish = min(end, start + timedelta(days=window_days - 1))
        windows += 1
        for raw in fetch(client, start, finish).values():
            record = decode_api_activity(raw)
            if record[0] in batch and batch[record[0]] != record:
                raise ValueError("activityId API ripetuto con valori diversi")
            batch[record[0]] = record
        start = finish + timedelta(days=1)
    merged = {row[0]: row for row in existing}
    merged.update(batch)
    compressed, total, checksum = encode_rows(list(merged.values()))
    store.publish(expected_version=version, cursor=end, compressed=compressed, checksum=checksum)
    return {"windows": windows, "fetched": len(batch), "total": total}


class FirestoreGarminStore:
    """Manifest and snapshot are committed in one Firestore transaction."""

    def __init__(self, client):
        self.client = client
        self.manifest = client.collection("wearables").document("manifest")
        self.snapshots = client.collection("garmin_snapshots")

    def read(self):
        manifest = self.manifest.get()
        if not manifest.exists:
            raise ValueError("Manifest cloud mancante: importa prima lo snapshot verificato")
        state = manifest.to_dict()
        active = state.get("garmin_active")
        if not active:
            raise ValueError("Snapshot Garmin iniziale mancante")
        snapshot = self.snapshots.document(active).get()
        if not snapshot.exists:
            raise ValueError("Snapshot Garmin attivo mancante")
        data = snapshot.to_dict()
        compressed = data.get("compressed")
        if hashlib.sha256(compressed).hexdigest() != data.get("sha256"):
            raise ValueError("Checksum snapshot Garmin non valido")
        from datetime import date
        return state["garmin_version"], date.fromisoformat(state["garmin_cursor"]), decode_rows(compressed)

    def publish(self, *, expected_version, cursor, compressed, checksum):
        from google.cloud import firestore

        if hashlib.sha256(compressed).hexdigest() != checksum:
            raise ValueError("Checksum Garmin non valido")
        decode_rows(compressed)
        identifier = uuid.uuid4().hex
        snapshot_ref = self.snapshots.document(identifier)
        transaction = self.client.transaction()

        @firestore.transactional
        def commit(tx):
            current = self.manifest.get(transaction=tx)
            if not current.exists or current.to_dict().get("garmin_version") != expected_version:
                raise RuntimeError("Sync Garmin concorrente: versione cambiata")
            tx.set(snapshot_ref, {"compressed": compressed, "sha256": checksum,
                                  "schema_version": 1, "created_at": datetime.now(timezone.utc)})
            tx.set(self.manifest, {"garmin_active": identifier,
                                   "garmin_version": expected_version + 1,
                                   "garmin_cursor": cursor.isoformat(),
                                   "garmin_last_success": datetime.now(timezone.utc)}, merge=True)

        commit(transaction)

    def bootstrap(self, compressed):
        """First private import, called only after approval and access checks."""
        from google.cloud import firestore

        rows = decode_rows(compressed)
        checksum = hashlib.sha256(compressed).hexdigest()
        cursor = max(row[3].date() for row in rows)
        identifier = uuid.uuid4().hex
        snapshot_ref = self.snapshots.document(identifier)
        transaction = self.client.transaction()

        @firestore.transactional
        def commit(tx):
            current = self.manifest.get(transaction=tx)
            if current.exists and current.to_dict().get("garmin_active"):
                raise RuntimeError("Snapshot Garmin cloud già presente")
            tx.set(snapshot_ref, {"compressed": compressed, "sha256": checksum,
                                  "schema_version": 1, "created_at": datetime.now(timezone.utc)})
            tx.set(self.manifest, {"garmin_active": identifier, "garmin_version": 1,
                                   "garmin_cursor": cursor.isoformat(),
                                   "garmin_imported_at": datetime.now(timezone.utc)}, merge=True)

        commit(transaction)
        return {"activities": len(rows), "bytes": len(compressed), "sha256": checksum}

    def record_attempt(self, status, error_category=None):
        self.manifest.set({"garmin_last_attempt": datetime.now(timezone.utc),
                           "garmin_status": status,
                           "garmin_error_category": error_category}, merge=True)
