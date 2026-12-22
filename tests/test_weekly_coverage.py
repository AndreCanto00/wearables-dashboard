"""Missing data, true zeros and source gaps must stay distinguishable."""

from datetime import date, datetime, time, timedelta, timezone

import pytest

from backend.garmin import add_running_comparisons, add_running_detail
from backend.storage import connect, initialize
from backend.weekly import recent_comparison, weekly_report, weeks

FOCUS = date(2026, 2, 2)
TODAY = date(2026, 2, 9)
WEEK = timedelta(weeks=1)


@pytest.fixture
def db(tmp_path):
    """Five weeks with seven nights each and one gym hour every Monday."""
    with connect(tmp_path / "coverage.duckdb") as connection:
        initialize(connection)
        for index in range(35):
            day = FOCUS - 4 * WEEK + timedelta(days=index)
            wake = datetime.combine(day, time(7))
            onset = wake - timedelta(hours=8)
            connection.execute("INSERT INTO whoop_cycles VALUES (?, ?, NULL, ?, ?, 65, 60, 50)",
                               [wake, "UTC+01:00", onset, wake])
            connection.execute("INSERT INTO whoop_sleeps VALUES (?, ?, ?, ?, 420, false)",
                               [wake, "UTC+01:00", onset, wake])
            if day.weekday() == 0:
                add_workout(connection, day, "weightlifting", 60)
        yield connection


def add_workout(connection, day, activity, minutes):
    start = datetime.combine(day, time(18))
    connection.execute("INSERT INTO whoop_workouts VALUES (?, 'UTC+01:00', ?, ?, ?, ?, 8)",
                       [start, start, start + timedelta(minutes=minutes), activity, minutes])


def add_run(connection, identifier, day, meters=5000):
    start = datetime.combine(day, time(8))
    connection.execute("INSERT INTO garmin_activities VALUES (?, 'running', 'RUNNING', ?, ?, 1800, ?, 140)",
                       [identifier, start, start.replace(tzinfo=timezone.utc), meters])


def detail(connection, start=FOCUS):
    return add_running_detail(connection, weekly_report(connection, start, TODAY), TODAY)


def clear_week(connection, start):
    for table, column in (("whoop_cycles", "wake_onset"), ("whoop_sleeps", "wake_onset"),
                          ("whoop_workouts", "workout_start")):
        connection.execute(f"DELETE FROM {table} WHERE {column}::DATE >= ? AND {column}::DATE < ?",
                           [start, start + WEEK])


def test_week_without_whoop_data_is_missing_and_leaves_the_baseline(db):
    gap = FOCUS - 2 * WEEK
    clear_week(db, gap)
    assert weekly_report(db, gap, TODAY)["metrics"]["gym_minutes"]["value"] is None
    focus = weekly_report(db, FOCUS, TODAY)["metrics"]["gym_minutes"]
    assert (focus["value"], focus["baseline"], focus["baseline_weeks"]) == (60, 60, 3)


def test_worn_week_without_gym_is_a_real_zero(db):
    db.execute("DELETE FROM whoop_workouts WHERE workout_start::DATE >= ?", [FOCUS])
    gym = weekly_report(db, FOCUS, TODAY)["metrics"]["gym_minutes"]
    assert (gym["value"], gym["delta"]) == (0, -60)


def test_synced_week_without_runs_is_zero_in_detail_and_trends(db):
    for index in range(4):
        add_run(db, index + 1, FOCUS - (4 - index) * WEEK)
    assert detail(db)["metrics"]["run_km"]["value"] is None  # No proof of a sync yet.
    db.execute("INSERT INTO garmin_sync_state VALUES ('garmin', ?, NULL, 1)", [TODAY])
    run = detail(db)["metrics"]["run_km"]
    assert (run["value"], run["samples"], run["baseline"], run["delta"]) == (0, 0, 5, -5)
    trend = add_running_comparisons(db, recent_comparison(db, weeks(db, TODAY)["weeks"], TODAY), TODAY)
    assert trend[0]["metrics"]["run_km"]["value"] == 0


def test_sync_during_sunday_does_not_prove_that_sunday_is_complete(db):
    add_run(db, 1, FOCUS - 4 * WEEK)
    db.execute("INSERT INTO garmin_sync_state VALUES ('garmin', ?, NULL, 1)", [FOCUS + timedelta(days=6)])
    result = detail(db)
    assert result["garmin_coverage"]["to"] == FOCUS + timedelta(days=5)
    assert result["metrics"]["run_km"]["delta"] is None


def test_whoop_run_is_shown_only_on_days_without_a_garmin_run(db):
    tuesday, wednesday = FOCUS + timedelta(days=1), FOCUS + timedelta(days=2)
    add_workout(db, tuesday, "running", 30)
    add_workout(db, wednesday, "running", 40)
    add_run(db, 1, tuesday)
    result = detail(db)
    assert [len(day["whoop_runs"]) for day in result["days"]] == [0, 0, 1, 0, 0, 0, 0]
    assert result["metrics"]["run_km"]["value"] == 5
    assert result["metrics"]["gym_minutes"]["value"] == 60


def test_whoop_runs_are_visible_without_any_garmin_data(db):
    add_workout(db, FOCUS, "running", 30)
    assert len(detail(db)["days"][0]["whoop_runs"]) == 1


def test_sunday_workout_links_to_monday_wake_up(db):
    sunday = FOCUS - timedelta(days=1)
    add_workout(db, sunday, "weightlifting", 45)
    session = weekly_report(db, FOCUS - WEEK, TODAY)["days"][6]["workouts"][0]
    assert session["following_sleep"]["day"] == FOCUS
