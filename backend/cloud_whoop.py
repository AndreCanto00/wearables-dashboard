"""Validate complete WHOOP CSV batches and store only normalized snapshots."""

import gzip
import hashlib
import json
import uuid
from datetime import datetime, timezone
from io import BytesIO

from .import_whoop import FORMATS, read_rows

MAX_COMPRESSED = 800 * 1024
MAX_UNCOMPRESSED = 8 * 1024 * 1024


def parse_batch(folder):
    batch = {
        kind: read_rows(folder / filename, key_size, columns)
        for kind, (filename, key_size, columns) in FORMATS.items()
    }
    if not batch["cycles"] or not batch["sleeps"]:
        raise ValueError("Export WHOOP senza cicli o sonni")
    return batch


def encode_batch(batch):
    if set(batch) != set(FORMATS):
        raise ValueError("Batch WHOOP incompleto")
    tables = {}
    for kind, (_, _, columns) in FORMATS.items():
        rows = batch[kind]
        if len(rows) > 20_000:
            raise ValueError("Troppi record WHOOP")
        tables[kind] = [
            [value.isoformat() if isinstance(value, datetime) else value for value in row]
            for row in rows
        ]
        if any(len(row) != len(columns) for row in rows):
            raise ValueError("Schema WHOOP invalido")
    content = json.dumps({"schema_version": 1, "source": "whoop", "tables": tables},
                         separators=(",", ":"), ensure_ascii=False).encode()
    if len(content) > MAX_UNCOMPRESSED:
        raise ValueError("Snapshot WHOOP decompresso oltre il limite")
    compressed = gzip.compress(content, compresslevel=9, mtime=0)
    if len(compressed) > MAX_COMPRESSED:
        raise ValueError("Snapshot WHOOP compresso oltre il limite Firestore")
    return compressed, hashlib.sha256(compressed).hexdigest()


def decode_batch(compressed):
    if not isinstance(compressed, bytes) or len(compressed) > MAX_COMPRESSED:
        raise ValueError("Snapshot WHOOP compresso invalido")
    try:
        with gzip.GzipFile(fileobj=BytesIO(compressed)) as stream:
            content = stream.read(MAX_UNCOMPRESSED + 1)
        if len(content) > MAX_UNCOMPRESSED:
            raise ValueError("Snapshot WHOOP decompresso oltre il limite")
        document = json.loads(content)
        if document.get("schema_version") != 1 or document.get("source") != "whoop":
            raise ValueError("Schema snapshot WHOOP non supportato")
        raw_tables = document["tables"]
        if set(raw_tables) != set(FORMATS):
            raise ValueError("Tabelle WHOOP incomplete")
        batch = {}
        for kind, (_, key_size, columns) in FORMATS.items():
            rows, seen = [], set()
            for raw in raw_tables[kind]:
                if len(raw) != len(columns):
                    raise ValueError("Riga WHOOP invalida")
                values = []
                for value, (_, parse, required) in zip(raw, columns):
                    if value is None and not required:
                        values.append(None)
                    elif value is None:
                        raise ValueError("Campo WHOOP obbligatorio mancante")
                    elif isinstance(value, bool):
                        values.append(parse(str(value).lower()))
                    else:
                        values.append(parse(str(value)))
                row = tuple(values)
                if row[:key_size] in seen:
                    raise ValueError("Chiave WHOOP duplicata")
                seen.add(row[:key_size])
                rows.append(row)
            batch[kind] = rows
        return batch
    except (OSError, EOFError, KeyError, TypeError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ValueError("Snapshot WHOOP invalido") from None


class FirestoreWhoopStore:
    def __init__(self, client):
        self.client = client
        self.manifest = client.collection("wearables").document("manifest")
        self.snapshots = client.collection("whoop_snapshots")

    def publish(self, compressed, checksum):
        from google.cloud import firestore

        if hashlib.sha256(compressed).hexdigest() != checksum:
            raise ValueError("Checksum WHOOP non valido")
        batch = decode_batch(compressed)
        identifier = uuid.uuid4().hex
        snapshot_ref = self.snapshots.document(identifier)
        transaction = self.client.transaction()

        @firestore.transactional
        def commit(tx):
            current = self.manifest.get(transaction=tx)
            if not current.exists or not current.to_dict().get("garmin_active"):
                raise ValueError("Importare prima lo snapshot Garmin")
            tx.set(snapshot_ref, {"compressed": compressed, "sha256": checksum,
                                  "schema_version": 1, "created_at": datetime.now(timezone.utc)})
            tx.set(self.manifest, {"whoop_active": identifier,
                                   "whoop_imported_at": datetime.now(timezone.utc)}, merge=True)

        commit(transaction)
        return {kind: len(rows) for kind, rows in batch.items()}
