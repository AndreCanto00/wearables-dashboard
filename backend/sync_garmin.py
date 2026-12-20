"""Incremental local Garmin sync. API units must be confirmed by probe first."""

import argparse
import json
from datetime import datetime, timedelta, timezone

from .import_garmin import ROME, numeric
from .probe_garmin import api_times, fetch_recent
from .storage import connect, database_path, initialize


def decode_api_activity(raw):
    identifier = raw.get("activityId")
    if type(identifier) is not int or identifier <= 0:
        raise ValueError("activityId API non valido")
    kind = raw.get("activityType")
    if isinstance(kind, dict):
        kind = kind.get("typeKey")
    if not isinstance(kind, str) or not kind:
        raise ValueError("activityType API non valido")
    sport = raw.get("sportType")
    if isinstance(sport, dict):
        sport = sport.get("typeKey")
    if sport is not None and not isinstance(sport, str):
        raise ValueError("sportType API non valido")
    utc, local = api_times(raw)
    if utc is None or local is None:
        raise ValueError("orari API assenti o ambigui")
    return (identifier, kind, sport, local, utc, numeric(raw.get("duration")),
            numeric(raw.get("distance")), numeric(raw.get("averageHR")))


def sync_window(client, db_path, *, end, overlap_days=7, window_days=30, fetch=fetch_recent):
    if overlap_days < 0 or not 1 <= window_days <= 90:
        raise ValueError("Finestra o sovrapposizione non valida")
    with connect(db_path) as db:
        initialize(db)
        state = db.execute("SELECT cursor_date, version FROM garmin_sync_state WHERE name='garmin'").fetchone()
        if state:
            cursor, version = state
        else:
            archive_end = db.execute("SELECT MAX(CAST(starts_at AS DATE)) FROM garmin_activities").fetchone()[0]
            if archive_end is None:
                raise ValueError("Importa prima l'archivio Garmin")
            cursor, version = archive_end - timedelta(days=1), 0
    start = cursor - timedelta(days=overlap_days) + timedelta(days=1)
    if start > end:
        start = end - timedelta(days=overlap_days)
    windows = []
    while start <= end:
        finish = min(end, start + timedelta(days=window_days - 1))
        windows.append((start, finish))
        start = finish + timedelta(days=1)
    batch = {}
    for first, last in windows:
        for raw in fetch(client, first, last).values():
            record = decode_api_activity(raw)
            if record[0] in batch and batch[record[0]] != record:
                raise ValueError("activityId API ripetuto con valori diversi")
            batch[record[0]] = record
    with connect(db_path) as db:
        db.begin()
        try:
            initialize(db)
            current = db.execute("SELECT cursor_date, version FROM garmin_sync_state WHERE name='garmin'").fetchone()
            if current != state:
                raise RuntimeError("Sync Garmin concorrente: stato cambiato; ripeti la lettura")
            if batch:
                db.executemany("INSERT OR REPLACE INTO garmin_activities VALUES (?, ?, ?, ?, ?, ?, ?, ?)", list(batch.values()))
            if state:
                db.execute("UPDATE garmin_sync_state SET cursor_date=?, last_success=?, version=? WHERE name='garmin'",
                           [end, datetime.now(timezone.utc), version + 1])
            else:
                db.execute("INSERT INTO garmin_sync_state VALUES ('garmin', ?, ?, ?)",
                           [end, datetime.now(timezone.utc), 1])
            db.commit()
        except Exception:
            db.rollback()
            raise
    return {"start": windows[0][0].isoformat(), "end": end.isoformat(),
            "windows": len(windows), "activities": len(batch)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--overlap-days", type=int, default=7)
    parser.add_argument("--window-days", type=int, default=30)
    parser.add_argument("--verified-api-mapping", action="store_true", help="Confirm that ID, UTC/local time and units matched the local archive in the probe")
    args = parser.parse_args()
    if not args.verified_api_mapping:
        parser.exit(2, "Esegui prima il probe e verifica ID, orari e unità; poi passa --verified-api-mapping.\n")
    try:
        from garmin_personal_api import GarminPersonalApiClient, PersonalApiAuthenticator, resolve_api_key
        key = resolve_api_key()
        with PersonalApiAuthenticator() as auth:
            token = auth.obtain_token(key)
        with GarminPersonalApiClient(token.access_token) as client:
            result = sync_window(client, database_path(), end=datetime.now(ROME).date(),
                                 overlap_days=args.overlap_days, window_days=args.window_days)
    except Exception as error:
        # Do not log request URLs, payloads, tokens or exception messages.
        status = getattr(error, "status_code", None)
        category = "credential" if status in (401, 403) else "rate_limit" if status == 429 else "remote_or_validation"
        parser.exit(1, f"Sync Garmin non riuscito: {category}. Storico e cursore invariati.\n")
    print(json.dumps(result))


if __name__ == "__main__":
    main()
