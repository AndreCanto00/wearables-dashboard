"""Paginated views of the normalized records from each device."""

from .weekly import records

# Only these server-defined tables, columns and sort orders are interpolated in SQL.
VIEWS = {
    "garmin": (
        "garmin_activities",
        "activity_id, activity_type, starts_at, duration_seconds, distance_meters, average_hr",
        "starts_at DESC, activity_id DESC",
        "activity_type",
    ),
    "whoop_sleep": (
        "whoop_sleeps",
        "sleep_onset, wake_onset, cycle_timezone, asleep_minutes, nap",
        "wake_onset DESC, sleep_onset DESC, cycle_start DESC, cycle_timezone",
        None,
    ),
    "whoop_recovery": (
        "whoop_cycles",
        "cycle_start, cycle_timezone, wake_onset, recovery, hrv, resting_hr",
        "coalesce(wake_onset, cycle_start) DESC, cycle_start DESC, cycle_timezone",
        None,
    ),
    "whoop_activities": (
        "whoop_workouts",
        "workout_start, workout_end, activity, duration, strain",
        "workout_start DESC, workout_end DESC, activity, cycle_start DESC, cycle_timezone",
        "activity",
    ),
}


def device_records(connection, view, limit, offset, activity):
    result = {"items": [], "total": 0, "activity_types": []}
    table, columns, order, filter_column = VIEWS[view]
    present = connection.execute("""
        SELECT count(*) FROM information_schema.tables
        WHERE table_schema = 'main' AND table_name = ?
    """, [table]).fetchone()[0]
    if not present:
        return result

    clause, params = "", []
    if filter_column:
        result["activity_types"] = [
            row[0] for row in connection.execute(
                f"SELECT DISTINCT {filter_column} FROM {table} ORDER BY 1"
            ).fetchall()
        ]
        if activity:
            clause, params = f" WHERE {filter_column} = ?", [activity]

    result["total"] = connection.execute(f"SELECT count(*) FROM {table}{clause}", params).fetchone()[0]
    result["items"] = records(
        connection,
        f"SELECT {columns} FROM {table}{clause} ORDER BY {order} LIMIT ? OFFSET ?",
        [*params, limit, offset],
    )
    return result
