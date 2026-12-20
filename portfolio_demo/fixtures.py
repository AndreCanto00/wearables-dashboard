"""Synthetic WHOOP-style CSVs and independently declared evaluation cases."""

import csv
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from pathlib import Path

from backend.import_whoop import FORMATS, import_whoop

FIRST_WEEK = date(2026, 1, 5)
FOCUS_WEEK = date(2026, 2, 2)
EVALUATION_DAY = date(2026, 2, 9)


@dataclass(frozen=True)
class Case:
    name: str
    gym: int
    sleep: int
    recovery: int
    expected_lead: str
    nights: int = 7
    recorded_days: int = 7


# The four reference weeks always have 120 min of gym, 420 min of sleep and 65% recovery.
# Each expected lead is a rubric label, independent of the SQL and the model.
CASES = (
    Case("settimana-stabile", 120, 420, 65, "stable"),
    Case("piu-palestra", 190, 421, 66, "gym"),
    Case("meno-sonno", 130, 365, 64, "sleep"),
    Case("recupero-basso", 125, 423, 43, "recovery"),
    Case("riposo-e-recupero", 105, 432, 86, "recovery"),
    Case("piu-sonno", 119, 475, 67, "sleep"),
    Case("nessuna-palestra", 0, 420, 66, "gym"),
    Case("palestra-e-sonno", 160, 360, 65, "sleep"),
    Case("palestra-e-recupero", 210, 424, 52, "gym"),
    Case("quattro-notti", 210, 380, 50, "coverage", nights=4),
    Case("settimana-parziale", 80, 405, 55, "coverage", nights=3, recorded_days=3),
    Case("variazioni-minime", 130, 415, 67, "stable"),
)


def stamp(day, hour):
    return datetime.combine(day, time(hour)).isoformat(sep=" ")


def make_csvs(case, folder):
    folder.mkdir(parents=True, exist_ok=True)
    records = {kind: [] for kind in FORMATS}
    for week_index in range(5):
        focus = week_index == 4
        gym, asleep, recovery = (case.gym, case.sleep, case.recovery) if focus else (120, 420, 65)
        nights = case.nights if focus else 7
        recorded_days = case.recorded_days if focus else 7
        for day_index in range(recorded_days):
            day = FIRST_WEEK + timedelta(weeks=week_index, days=day_index)
            previous_day = day - timedelta(days=1)
            cycle = {"Cycle start time": stamp(day, 7), "Cycle timezone": "UTC+01:00"}
            night = day_index < nights
            sleep_times = {"Sleep onset": stamp(previous_day, 23), "Wake onset": stamp(day, 7)} if night else {}
            records["cycles"].append({
                **cycle, **sleep_times,
                "Recovery score %": recovery if night else None,
                "Heart rate variability (ms)": 65 if night else None,
                "Resting heart rate (bpm)": 55 if night else None,
            })
            if night:
                records["sleeps"].append({
                    **cycle, **sleep_times, "Asleep duration (min)": asleep, "Nap": "false",
                })
            if day_index in (0, 2) and gym:
                start = datetime.combine(day, time(16))
                length = gym // 2 if day_index == 0 else gym - gym // 2
                records["workouts"].append({
                    **cycle, "Workout start time": start.isoformat(sep=" "),
                    "Workout end time": (start + timedelta(minutes=length)).isoformat(sep=" "),
                    "Activity name": "Weightlifting", "Duration (min)": length, "Activity Strain": 9,
                })

    for kind, (filename, _, fields) in FORMATS.items():
        with (folder / filename).open("w", encoding="utf-8", newline="") as file:
            writer = csv.DictWriter(file, [name for name, _, _ in fields])
            writer.writeheader()
            writer.writerows(records[kind])


def build_case(case, output: Path):
    csv_folder = output / "csv" / case.name
    database = output / "db" / f"{case.name}.duckdb"
    make_csvs(case, csv_folder)
    import_whoop(csv_folder, database)
    return database
