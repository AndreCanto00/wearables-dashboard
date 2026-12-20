import argparse
import csv
import math
import re
from datetime import datetime
from pathlib import Path

from .storage import connect, database_path, initialize


def timestamp(value):
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is not None:
        raise ValueError("expected a WHOOP local time with an offset in the cycle column")
    return parsed


def timezone(value):
    if not re.fullmatch(r"UTC(?:Z|[+-](?:0[0-9]|1[0-4]):[0-5][0-9])", value):
        raise ValueError("unrecognized WHOOP cycle offset")
    return value


def number(value):
    parsed = float(value)
    if not math.isfinite(parsed) or parsed < 0:
        raise ValueError("expected a finite nonnegative number")
    return parsed


def boolean(value):
    if value.lower() not in ("true", "false"):
        raise ValueError("expected true or false")
    return value.lower() == "true"


def label(value):
    if not value:
        raise ValueError("missing activity type")
    return value


CYCLE_KEY = [
    ("Cycle start time", timestamp, True),
    ("Cycle timezone", timezone, True),
]
FORMATS = {
    "cycles": (
        "physiological_cycles.csv", 2, CYCLE_KEY + [
            ("Cycle end time", timestamp, False),
            ("Sleep onset", timestamp, False),
            ("Wake onset", timestamp, False),
            ("Recovery score %", number, False),
            ("Heart rate variability (ms)", number, False),
            ("Resting heart rate (bpm)", number, False),
        ],
    ),
    "sleeps": (
        "sleeps.csv", 4, CYCLE_KEY + [
            ("Sleep onset", timestamp, True),
            ("Wake onset", timestamp, True),
            ("Asleep duration (min)", number, False),
            ("Nap", boolean, True),
        ],
    ),
    "workouts": (
        "workouts.csv", 5, CYCLE_KEY + [
            ("Workout start time", timestamp, True),
            ("Workout end time", timestamp, True),
            ("Activity name", label, True),
            ("Duration (min)", number, True),
            ("Activity Strain", number, False),
        ],
    ),
}


def read_rows(path, key_size, columns):
    rows = {}
    with path.open(encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        missing = {name for name, _, _ in columns} - set(reader.fieldnames or [])
        if missing:
            raise ValueError(f"{path.name}: missing columns: {', '.join(sorted(missing))}")
        for row in reader:
            values = []
            for name, parse, required in columns:
                value = (row[name] or "").strip()
                try:
                    values.append(parse(value) if value or required else None)
                except ValueError as error:
                    raise ValueError(f"{path.name}, row {reader.line_num}, {name}: {error}") from None
            record = tuple(values)
            key = record[:key_size]
            if key in rows and rows[key] != record:
                raise ValueError(f"{path.name}, row {reader.line_num}: duplicate key with different data")
            rows[key] = record
    return list(rows.values())


def import_whoop(folder, target):
    batch = {
        kind: read_rows(folder / filename, key_size, columns)
        for kind, (filename, key_size, columns) in FORMATS.items()
    }
    target.parent.mkdir(parents=True, exist_ok=True)
    with connect(target) as connection:
        connection.begin()
        try:
            initialize(connection)
            for kind, rows in batch.items():
                if rows:
                    params = ", ".join("?" for _ in FORMATS[kind][2])
                    connection.executemany(f"INSERT OR REPLACE INTO whoop_{kind} VALUES ({params})", rows)
            connection.commit()
        except Exception:
            connection.rollback()
            raise
    return {kind: len(rows) for kind, rows in batch.items()}


def main():
    parser = argparse.ArgumentParser(description="Import the three WHOOP CSVs into the local database.")
    parser.add_argument("folder", type=Path)
    parser.add_argument("--db", type=Path, default=database_path())
    args = parser.parse_args()
    try:
        counts = import_whoop(args.folder.expanduser(), args.db.expanduser())
    except (OSError, ValueError) as error:
        parser.exit(1, f"{error}\n")
    print(f"WHOOP import complete · {counts['cycles']} cycles · {counts['sleeps']} sleeps · {counts['workouts']} workouts")


if __name__ == "__main__":
    main()
