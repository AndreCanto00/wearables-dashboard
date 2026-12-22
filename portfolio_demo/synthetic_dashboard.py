"""Build a two-source dashboard database using invented records only."""

import json
import random
from datetime import datetime, timezone
from pathlib import Path

from backend.import_garmin import import_garmin
from backend.storage import connect
from backend.weekly import weekly_report
from backend.forecast import DAY
from backend.forecast_job import run as run_forecast
from backend.garmin import add_running_detail
from backend.read_model import build_database

from .fixtures import CASES, EVALUATION_DAY, FOCUS_WEEK, whoop_responses, whoop_state, workout


OUTPUT = Path(".demo-dashboard")


def vary_hrv(raw):
    """Give the demo plausible nightly HRV; the benchmark cases stay constant."""
    generator, level = random.Random(7), 0.0
    for row in raw["recovery"]:
        level = 0.6 * level + generator.gauss(0, 4)
        row["score"]["hrv_rmssd_milli"] = round(62 + level + generator.gauss(0, 5), 1)


def replay_forecasts(database):
    """Issue every forecast in order, each with only the nights before it."""
    target, end = FOCUS_WEEK - 28 * DAY + 3 * DAY, FOCUS_WEEK + 7 * DAY
    while target <= end:
        run_forecast(database, target=target)
        target += DAY


def build():
    if OUTPUT.exists() and not (OUTPUT / ".synthetic-only").is_file():
        raise RuntimeError("Output exists without the synthetic marker; choose an empty folder")
    OUTPUT.mkdir(exist_ok=True)
    (OUTPUT / ".synthetic-only").write_text("Generated exclusively from portfolio_demo fixtures.\n")
    database = OUTPUT / "dashboard.duckdb"
    if database.exists():
        database.unlink()

    case = next(case for case in CASES if case.name == "more-gym")
    raw = whoop_responses(case)
    raw["workouts"].append(workout(
        "run-both-devices", "cycle-2026-02-02", datetime(2026, 2, 2, 7), 30, "running"))
    vary_hrv(raw)
    build_database(database, [], whoop_state(raw))
    replay_forecasts(database)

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
        assert db.execute("SELECT count(*) FROM whoop_workouts WHERE activity = 'running'").fetchone()[0] == 1
    print(f"Synthetic dashboard ready: {database}")
    print("A 5 km run appears in both sources: 5 km and one run in the weekly total.")


if __name__ == "__main__":
    build()
