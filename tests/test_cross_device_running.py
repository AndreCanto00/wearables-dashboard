"""A run recorded by both devices contributes once to running distance."""

from datetime import date, datetime, timezone

from backend.devices import device_records
from backend.garmin import add_running_detail
from backend.storage import connect, initialize
from backend.weekly import weekly_report


def test_same_run_in_garmin_and_whoop_counts_once(tmp_path):
    with connect(tmp_path / "two-devices.duckdb") as db:
        initialize(db)
        start = datetime(2026, 12, 16, 7)
        end = datetime(2026, 12, 16, 7, 30)
        db.execute(
            "INSERT INTO whoop_workouts VALUES (?, ?, ?, ?, ?, ?, ?)",
            [start, "UTC+01:00", start, end, "Running", 30.0, 9.0],
        )
        garmin = [9000000000000000000, "running", "RUNNING", start,
                  datetime(2026, 12, 16, 6, tzinfo=timezone.utc), 1800.0, 5000.0, 145.0]
        db.execute("INSERT INTO garmin_activities VALUES (?, ?, ?, ?, ?, ?, ?, ?)", garmin)
        db.execute("INSERT OR REPLACE INTO garmin_activities VALUES (?, ?, ?, ?, ?, ?, ?, ?)", garmin)

        report = add_running_detail(
            db, weekly_report(db, date(2026, 12, 14), today=date(2026, 12, 23)),
            today=date(2026, 12, 23),
        )
        whoop = device_records(db, "whoop_activities", 25, 0, None)

        assert report["metrics"]["run_km"]["value"] == 5
        assert report["metrics"]["run_km"]["samples"] == 1
        assert sum(len(day["runs"]) for day in report["days"]) == 1
        assert report["metrics"]["gym_minutes"]["value"] == 0
        assert whoop["total"] == 1
        assert db.execute("SELECT count(*) FROM garmin_activities").fetchone()[0] == 1
