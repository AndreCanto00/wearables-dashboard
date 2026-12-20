"""Build a two-source dashboard database using invented records only."""

import csv
import json
from datetime import datetime, timezone
from pathlib import Path

from backend.import_garmin import import_garmin
from backend.import_whoop import FORMATS, import_whoop
from backend.storage import connect
from backend.weekly import weekly_report
from backend.garmin import add_running_detail

from .fixtures import CASES, FOCUS_WEEK, EVALUATION_DAY, make_csvs


OUTPUT = Path(".demo-dashboard")


def build():
    if OUTPUT.exists() and not (OUTPUT / ".synthetic-only").is_file():
        raise RuntimeError("Output esistente senza marker sintetico; scegli una cartella libera")
    OUTPUT.mkdir(exist_ok=True)
    (OUTPUT / ".synthetic-only").write_text("Generated exclusively from portfolio_demo fixtures.\n")
    database = OUTPUT / "dashboard.duckdb"
    if database.exists():
        database.unlink()

    csv_folder = OUTPUT / "whoop-csv"
    case = next(case for case in CASES if case.name == "piu-palestra")
    make_csvs(case, csv_folder)
    workout_file = csv_folder / FORMATS["workouts"][0]
    fields = [name for name, _, _ in FORMATS["workouts"][2]]
    with workout_file.open("a", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writerow({
            "Cycle start time": "2026-02-02 07:00:00",
            "Cycle timezone": "UTC+01:00",
            "Workout start time": "2026-02-02 07:00:00",
            "Workout end time": "2026-02-02 07:30:00",
            "Activity name": "Running",
            "Duration (min)": 30,
            "Activity Strain": 9,
        })
    import_whoop(csv_folder, database)

    garmin_folder = OUTPUT / "garmin-export"
    garmin_folder.mkdir(exist_ok=True)
    utc_start = datetime(2026, 2, 2, 6, tzinfo=timezone.utc)
    local_wall_time = datetime(2026, 2, 2, 7, tzinfo=timezone.utc)
    activity = {
        "activityId": 9000000000000000000,
        "activityType": "running",
        "sportType": "RUNNING",
        "startTimeGmt": int(utc_start.timestamp() * 1000),
        "startTimeLocal": int(local_wall_time.timestamp() * 1000),
        "duration": 30 * 60 * 1000,
        "distance": 5_000 * 100,
        "avgHr": 145,
    }
    (garmin_folder / "demo_summarizedActivities.json").write_text(
        json.dumps([{"summarizedActivitiesExport": [activity]}]) + "\n", encoding="utf-8"
    )
    import_garmin(garmin_folder, database)

    with connect(database, read_only=True) as db:
        report = add_running_detail(db, weekly_report(db, FOCUS_WEEK, EVALUATION_DAY), EVALUATION_DAY)
        assert report["metrics"]["run_km"]["value"] == 5
        assert report["metrics"]["run_km"]["samples"] == 1
        assert db.execute("SELECT count(*) FROM garmin_activities").fetchone()[0] == 1
        assert db.execute("SELECT count(*) FROM whoop_workouts WHERE activity = 'Running'").fetchone()[0] == 1
    print(f"Dashboard sintetica pronta: {database}")
    print("Corsa da 5 km presente in due sorgenti: 5 km e una corsa nel totale settimanale.")


if __name__ == "__main__":
    build()
