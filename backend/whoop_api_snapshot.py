"""Deterministic, bounded WHOOP API snapshot serialization; no cloud I/O."""

import gzip
import hashlib
import json
from datetime import datetime
from io import BytesIO

from .whoop_api_identity import COLLECTIONS

MAX_COMPRESSED = 800 * 1024
MAX_UNCOMPRESSED = 8 * 1024 * 1024
FIELDS = {
    "cycles": {"api_id", "start_utc", "end_utc", "api_offset", "start_local_api", "end_local_api"},
    "recovery": {"api_id", "cycle_api_id", "sleep_api_id", "recovery", "hrv_ms", "resting_hr"},
    "sleeps": {"api_id", "cycle_api_id", "start_utc", "end_utc", "api_offset", "start_local_api", "end_local_api", "nap", "asleep_minutes"},
    "workouts": {"api_id", "cycle_api_id", "start_utc", "end_utc", "api_offset", "start_local_api", "end_local_api", "activity", "duration_minutes", "strain"},
}


def _validate(state):
    if not isinstance(state, dict) or set(state) != {"cursor_end_utc", "records"}:
        raise ValueError("Invalid WHOOP snapshot state")
    records = state["records"]
    cursor = state["cursor_end_utc"]
    if cursor is not None:
        if not isinstance(cursor, str):
            raise ValueError("Invalid WHOOP snapshot cursor")
        try:
            parsed = datetime.fromisoformat(cursor.replace("Z", "+00:00"))
        except ValueError:
            raise ValueError("Invalid WHOOP snapshot cursor") from None
        if parsed.tzinfo is None:
            raise ValueError("WHOOP snapshot cursor has no timezone")
    if not isinstance(records, dict) or set(records) != set(COLLECTIONS):
        raise ValueError("Incomplete WHOOP snapshot collections")
    for kind in COLLECTIONS:
        rows = records[kind]
        if not isinstance(rows, dict) or len(rows) > 20_000:
            raise ValueError("Invalid WHOOP record count")
        for key, row in rows.items():
            if (not isinstance(key, str) or not key or not isinstance(row, dict)
                    or set(row) != FIELDS[kind] or row["api_id"] != key):
                raise ValueError("Invalid WHOOP snapshot fields")


def encode_snapshot(state):
    _validate(state)
    document = {"schema_version": 2, "source": "whoop_api", **state}
    raw = json.dumps(document, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    if len(raw) > MAX_UNCOMPRESSED:
        raise ValueError("Decompressed WHOOP snapshot exceeds the limit")
    compressed = gzip.compress(raw, compresslevel=9, mtime=0)
    if len(compressed) > MAX_COMPRESSED:
        raise ValueError("Compressed WHOOP snapshot exceeds the limit")
    return compressed, hashlib.sha256(compressed).hexdigest()


def decode_snapshot(compressed, checksum):
    if not isinstance(compressed, bytes) or len(compressed) > MAX_COMPRESSED:
        raise ValueError("Invalid compressed WHOOP snapshot")
    if hashlib.sha256(compressed).hexdigest() != checksum:
        raise ValueError("Invalid WHOOP snapshot checksum")
    try:
        with gzip.GzipFile(fileobj=BytesIO(compressed)) as stream:
            raw = stream.read(MAX_UNCOMPRESSED + 1)
        if len(raw) > MAX_UNCOMPRESSED:
            raise ValueError("Decompressed WHOOP snapshot exceeds the limit")
        document = json.loads(raw)
    except (OSError, EOFError, UnicodeDecodeError, json.JSONDecodeError):
        raise ValueError("Invalid WHOOP snapshot") from None
    if not isinstance(document, dict) or document.get("schema_version") != 2 or document.get("source") != "whoop_api":
        raise ValueError("Unsupported WHOOP snapshot version")
    state = {"cursor_end_utc": document.get("cursor_end_utc"), "records": document.get("records")}
    _validate(state)
    return state
