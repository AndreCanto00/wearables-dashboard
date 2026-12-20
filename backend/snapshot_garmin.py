"""Export only normalized Garmin columns for a future private cloud import."""

import argparse
import gzip
import hashlib
import json
import os
import tempfile
from io import BytesIO
from datetime import datetime
from datetime import timezone
from pathlib import Path

from .storage import connect, database_path

SCHEMA_VERSION = 1
MAX_RECORDS = 10_000
MAX_UNCOMPRESSED = 8 * 1024 * 1024
MAX_COMPRESSED = 800 * 1024
DEFAULT_OUTPUT = Path.home() / ".local/share/wearables-dashboard/garmin-snapshot.json.gz"


def build_snapshot(db):
    rows = db.execute("""
        SELECT activity_id, activity_type, sport_type, starts_at, starts_at_utc,
               duration_seconds, distance_meters, average_hr
        FROM garmin_activities ORDER BY activity_id
    """).fetchall()
    if not rows or len(rows) > MAX_RECORDS:
        raise ValueError("Garmin activity count is out of range")
    return encode_rows(rows)


def encode_rows(rows):
    if not rows or len(rows) > MAX_RECORDS:
        raise ValueError("Garmin activity count is out of range")
    records = []
    seen = set()
    for identifier, kind, sport, local, utc, duration, distance, hr in sorted(rows, key=lambda row: row[0]):
        if type(identifier) is not int or identifier <= 0 or identifier in seen:
            raise ValueError("Duplicate or invalid Garmin ID in snapshot")
        seen.add(identifier)
        if utc.tzinfo is None:
            utc = utc.replace(tzinfo=timezone.utc)
        records.append([identifier, kind, sport, local.isoformat(),
                        utc.astimezone(timezone.utc).isoformat(), duration, distance, hr])
    content = json.dumps({"schema_version": SCHEMA_VERSION, "source": "garmin",
                          "records": records}, separators=(",", ":"), ensure_ascii=False).encode()
    if len(content) > MAX_UNCOMPRESSED:
        raise ValueError("Decompressed Garmin snapshot exceeds the limit")
    compressed = gzip.compress(content, compresslevel=9, mtime=0)
    if len(compressed) > MAX_COMPRESSED:
        raise ValueError("Compressed Garmin snapshot exceeds the Firestore limit")
    return compressed, len(rows), hashlib.sha256(compressed).hexdigest()


def decode_rows(compressed):
    if not isinstance(compressed, bytes) or len(compressed) > MAX_COMPRESSED:
        raise ValueError("Compressed Garmin snapshot exceeds the limit")
    try:
        with gzip.GzipFile(fileobj=BytesIO(compressed)) as stream:
            content = stream.read(MAX_UNCOMPRESSED + 1)
        if len(content) > MAX_UNCOMPRESSED:
            raise ValueError("Decompressed Garmin snapshot exceeds the limit")
        document = json.loads(content)
        if document.get("schema_version") != SCHEMA_VERSION or document.get("source") != "garmin":
            raise ValueError("Unsupported Garmin snapshot schema")
        rows = []
        for raw in document["records"]:
            if not isinstance(raw, list) or len(raw) != 8:
                raise ValueError("Invalid Garmin snapshot record")
            rows.append((raw[0], raw[1], raw[2], datetime.fromisoformat(raw[3]),
                         datetime.fromisoformat(raw[4]), raw[5], raw[6], raw[7]))
        # Re-encode to enforce ID uniqueness and canonical row structure.
        encode_rows(rows)
        return rows
    except (OSError, EOFError, KeyError, TypeError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ValueError("Invalid Garmin snapshot") from None


def export_snapshot(db_path, output):
    output = Path(output).expanduser().resolve()
    if output.is_relative_to(Path(__file__).resolve().parents[1]):
        raise ValueError("The personal snapshot must stay outside the project")
    with connect(db_path, read_only=True) as db:
        compressed, count, checksum = build_snapshot(db)
    output.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd, temporary = tempfile.mkstemp(prefix=".garmin-snapshot-", dir=output.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(compressed)
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(temporary, 0o600)
        os.replace(temporary, output)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
    return {"activities": count, "bytes": len(compressed), "sha256": checksum}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=database_path())
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    try:
        result = export_snapshot(args.db, args.output)
    except (OSError, ValueError) as error:
        parser.exit(1, f"Garmin export rejected: {error}\n")
    print(json.dumps(result))


if __name__ == "__main__":
    main()
