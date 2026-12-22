"""Read Garmin activity summaries and compute the running comparison."""

from .weekly import DAY, WEEK, comparison, full_week, group_by_week, records

RUN_TYPES = ("running", "treadmill_running", "trail_running", "track_running", "indoor_running", "ultra_run", "virtual_run")


def garmin_coverage(connection):
    """Return the first activity day and the last day known to be fully synced.

    A successful sync proves coverage up to the day before its cursor, even
    without activities. The cursor day itself may still receive activities.
    """
    existing = connection.execute("""
        SELECT count(*) FROM information_schema.tables
        WHERE table_schema = 'main' AND table_name = 'garmin_activities'
    """).fetchone()[0]
    if not existing:
        return None
    first, last = connection.execute("SELECT min(starts_at)::DATE, max(starts_at)::DATE FROM garmin_activities").fetchone()
    if first is None:
        return None
    state = connection.execute("SELECT cursor_date FROM garmin_sync_state WHERE name = 'garmin'").fetchone()
    if state and state[0]:
        last = max(last, state[0] - DAY)
    return first, last


def running_records(connection, start, end):
    params = ", ".join("?" for _ in RUN_TYPES)
    return records(connection, f"""
        SELECT activity_id, activity_type, starts_at, starts_at::DATE AS day,
               duration_seconds, distance_meters, average_hr
        FROM garmin_activities
        WHERE starts_at::DATE >= ? AND starts_at::DATE < ?
          AND (sport_type = 'RUNNING' OR activity_type IN ({params}))
        ORDER BY starts_at
    """, [start, end, *RUN_TYPES])


def known_kilometers(runs):
    if any(run["distance_meters"] is None for run in runs):
        return None
    return sum(run["distance_meters"] for run in runs) / 1000


def weekly_running(start, first, last, today, runs_by_week):
    end = start + WEEK
    runs = runs_by_week.get(start, [])
    baseline = []
    for index in range(1, 5):
        history_week = start - index * WEEK
        if full_week(history_week, first, last, today):
            distance = known_kilometers(runs_by_week.get(history_week, []))
            if distance is not None:
                baseline.append(distance)
    within_coverage = first < end and start <= last
    return comparison(
        known_kilometers(runs) if within_coverage else None,
        len(runs), baseline, full_week(start, first, last, today),
    )


def add_running_comparisons(connection, weeks, today):
    period = garmin_coverage(connection)
    if not weeks or not period:
        return weeks
    first, last = period
    runs = running_records(connection, weeks[-1]["start"] - 4 * WEEK, weeks[0]["end"] + DAY)
    by_week = group_by_week(runs)
    for week in weeks:
        week["metrics"]["run_km"] = weekly_running(week["start"], first, last, today, by_week)
    return weeks


def add_running_detail(connection, week, today):
    period = garmin_coverage(connection)
    if not period:
        return week
    first, last = period
    start = week["start"]
    runs = running_records(connection, start - 4 * WEEK, start + WEEK)
    week["metrics"]["run_km"] = weekly_running(start, first, last, today, group_by_week(runs))
    week["garmin_coverage"] = {"from": first, "to": last}
    for day in week["days"]:
        day["runs"] = [run for run in runs if run["day"] == day["date"]]
        if day["runs"]:
            day["whoop_runs"] = []
    return week
