"""A run recorded by both devices contributes once to running distance."""

from datetime import date, datetime, timedelta, timezone

from backend.devices import device_records
from backend.garmin import add_running_detail
from backend.storage import connect, initialize
from backend.weekly import recent_comparison, weekly_report, weeks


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


def test_week_shows_other_whoop_activities_and_counts_lowercase_gym(tmp_path):
    with connect(tmp_path / "whoop-activities.duckdb") as db:
        initialize(db)
        selected = date(2026, 12, 7)

        def add(day, activity, minutes):
            start = datetime.combine(day, datetime.min.time()).replace(hour=18)
            db.execute(
                "INSERT INTO whoop_workouts VALUES (?, ?, ?, ?, ?, ?, ?)",
                [start, "UTC+01:00", start, start + timedelta(minutes=minutes),
                 activity, minutes, 5.0],
            )

        for weeks_ago in range(1, 5):
            add(selected - weeks_ago * timedelta(weeks=1), "weightlifting", 30)
        add(selected + timedelta(days=1), "weightlifting", 60)
        add(selected + timedelta(days=2), "walking", 40)
        add(selected + timedelta(days=3), "cycling", 45)
        add(selected + timedelta(days=4), "running", 35)
        add(selected + timedelta(days=6), "dance", 20)

        report = weekly_report(db, selected, today=date(2026, 12, 20))
        displayed = [item["activity"] for day in report["days"] for item in day["workouts"]]
        whoop = device_records(db, "whoop_activities", 25, 0, None)

        assert report["metrics"]["gym_minutes"]["value"] == 60
        assert report["metrics"]["gym_minutes"]["samples"] == 1
        assert report["metrics"]["gym_minutes"]["baseline"] == 30
        assert report["metrics"]["gym_minutes"]["delta"] == 30
        assert displayed == ["weightlifting", "walking", "cycling", "dance"]
        assert whoop["total"] == 9  # The WHOOP source view retains its run.


def test_weekly_trends_include_hrv_and_resting_hr_without_inventing_missing_values(tmp_path):
    with connect(tmp_path / "trends.duckdb") as db:
        initialize(db)
        monday = date(2026, 12, 7)
        for index in range(7):
            wake = datetime.combine(monday + timedelta(days=index), datetime.min.time()).replace(hour=7)
            onset = wake - timedelta(hours=8)
            values = [wake, "UTC+01:00", None, onset, wake,
                      50.0 + index if index < 5 else None,
                      60.0 + index if index < 5 else None,
                      40.0 + index if index < 5 else None]
            db.execute("INSERT INTO whoop_cycles VALUES (?, ?, ?, ?, ?, ?, ?, ?)", values)
            db.execute("INSERT INTO whoop_sleeps VALUES (?, ?, ?, ?, ?, ?)",
                       [wake, "UTC+01:00", onset, wake, 420.0, False])

        result = recent_comparison(db, weeks(db, today=date(2026, 12, 20))["weeks"],
                                   today=date(2026, 12, 20))
        assert len(result) == 1
        assert result[0]["metrics"]["hrv"]["value"] == 62
        assert result[0]["metrics"]["resting_hr"]["value"] == 42
        assert result[0]["metrics"]["hrv"]["samples"] == 5
        assert result[0]["metrics"]["hrv"]["delta"] is None
