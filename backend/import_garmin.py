"""Import the Garmin Connect summarizedActivities JSON archive."""

import argparse
import json
import math
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from .garmin import RUN_TYPES
from .storage import connect, database_path, initialize

ROME = ZoneInfo("Europe/Rome")


def numeric(value):
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0:
        raise ValueError("atteso un numero finito e non negativo")
    return value


def decode_activity(raw):
    identifier = raw["activityId"]
    if isinstance(identifier, bool) or not isinstance(identifier, int) or identifier <= 0:
        raise ValueError("activityId non valido")
    kind = raw["activityType"]
    if not isinstance(kind, str) or not kind.strip():
        raise ValueError("activityType non valido")
    absolute = datetime.fromtimestamp(numeric(raw["startTimeGmt"]) / 1000, tz=timezone.utc)
    local_value = numeric(raw.get("startTimeLocal"))
    local = (
        datetime.fromtimestamp(local_value / 1000, tz=timezone.utc).replace(tzinfo=None)
        if local_value is not None
        else absolute.astimezone(ROME).replace(tzinfo=None)
    )
    duration = numeric(raw.get("duration"))
    distance = numeric(raw.get("distance"))
    return (
        identifier, kind, raw.get("sportType"), local, absolute,
        duration / 1000 if duration is not None else None,
        distance / 100 if distance is not None else None,
        numeric(raw.get("avgHr")),
    )


def import_garmin(folder, target):
    paths = sorted(folder.rglob("*_summarizedActivities.json"))
    if not paths:
        raise ValueError("Nessun file *_summarizedActivities.json trovato nell'archivio Garmin.")
    batch = {}
    for number, path in enumerate(paths, start=1):
        try:
            groups = json.loads(path.read_text(encoding="utf-8-sig"))
            for group in groups:
                for raw in group["summarizedActivitiesExport"]:
                    record = decode_activity(raw)
                    key = record[0]
                    if key in batch and batch[key] != record:
                        raise ValueError("activityId duplicato con dati diversi")
                    batch[key] = record
        except (KeyError, TypeError, ValueError, OverflowError) as error:
            raise ValueError(f"Riepilogo Garmin {number}: {error}") from None
    if not batch:
        raise ValueError("I file Garmin non contengono attività.")
    target.parent.mkdir(parents=True, exist_ok=True)
    with connect(target) as connection:
        connection.begin()
        try:
            initialize(connection)
            connection.executemany("INSERT OR REPLACE INTO garmin_activities VALUES (?, ?, ?, ?, ?, ?, ?, ?)", list(batch.values()))
            connection.commit()
        except Exception:
            connection.rollback()
            raise
    runs = sum(row[1] in RUN_TYPES or row[2] == "RUNNING" for row in batch.values())
    return len(batch), runs


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--db", type=Path, default=database_path())
    args = parser.parse_args()
    try:
        activities, runs = import_garmin(args.folder.expanduser(), args.db.expanduser())
    except (OSError, ValueError) as error:
        parser.exit(1, f"{error}\n")
    print(f"Import Garmin completato · {activities} attività · {runs} corse")


if __name__ == "__main__":
    main()
