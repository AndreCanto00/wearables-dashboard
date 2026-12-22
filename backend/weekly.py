from collections import defaultdict
from datetime import datetime, timedelta
from statistics import median
from zoneinfo import ZoneInfo

ROME = ZoneInfo("Europe/Rome")
DAY = timedelta(days=1)
WEEK = timedelta(weeks=1)
GYM_ACTIVITIES = frozenset(("weightlifting", "bodybuilding"))
RUN_ACTIVITIES = frozenset((
    "run", "running", "treadmill-running", "trail-running", "track-running",
    "indoor-running", "ultra-run", "virtual-run",
))
NIGHT_METRICS = {
    "sleep_minutes": "asleep_minutes",
    "recovery": "recovery",
    "hrv": "hrv",
    "resting_hr": "resting_hr",
}
COMPARISON_WEEKS = 12
COMPARISON_METRICS = ("gym_minutes", "sleep_minutes", "recovery", "hrv", "resting_hr")


def monday(day):
    return day - timedelta(days=day.weekday())


def current_day():
    return datetime.now(ROME).date()


def coverage(connection):
    return connection.execute("""
        SELECT min(day), max(day) FROM (
            SELECT cycle_start::DATE AS day FROM whoop_cycles
            UNION ALL SELECT wake_onset::DATE FROM whoop_sleeps
            UNION ALL SELECT workout_start::DATE FROM whoop_workouts
        )
    """).fetchone()


def weeks(connection, today=None):
    today = today or current_day()
    first, last = coverage(connection)
    if first is None:
        return {"weeks": [], "default_week": None}
    start = monday(first)
    end = monday(min(last, today))
    choices = []
    while end >= start:
        choices.append({
            "start": end,
            "end": end + 6 * DAY,
            "complete": full_week(end, first, last, today),
        })
        end -= WEEK
    default = next((week for week in choices if week["complete"]), None)
    if default is None and choices:
        default = choices[0]
    return {"weeks": choices, "default_week": default["start"] if default else None}


def full_week(start, first, last, today):
    return first is not None and first <= start and start + 6 * DAY <= last and start + WEEK <= today


def records(connection, query, params):
    cursor = connection.execute(query, params)
    fields = [column[0] for column in cursor.description]
    return [dict(zip(fields, row, strict=True)) for row in cursor.fetchall()]


def activity_key(value):
    return (value or "").casefold().replace("_", "-").replace(" ", "-")


def is_gym_activity(value):
    return activity_key(value) in GYM_ACTIVITIES


def is_running_activity(value):
    return activity_key(value) in RUN_ACTIVITIES


def activity_records(connection, history_start, end):
    """Return every WHOOP workout, runs included, and every main night."""
    workouts = records(connection, """
        SELECT workout_start AS starts_at, workout_end AS ends_at,
               workout_start::DATE AS day, activity, duration, strain
        FROM whoop_workouts
        WHERE workout_start::DATE >= ? AND workout_start::DATE < ?
        ORDER BY workout_start
    """, [history_start, end])
    nights = records(connection, """
        SELECT s.sleep_onset AS starts_at, s.wake_onset AS ends_at,
               s.wake_onset::DATE AS day, s.asleep_minutes, c.recovery, c.hrv, c.resting_hr
        FROM whoop_sleeps AS s
        LEFT JOIN whoop_cycles AS c
          ON c.cycle_start = s.cycle_start AND c.cycle_timezone = s.cycle_timezone
          AND c.sleep_onset = s.sleep_onset AND c.wake_onset = s.wake_onset
        WHERE NOT s.nap AND s.wake_onset::DATE >= ? AND s.wake_onset::DATE < ?
        ORDER BY s.sleep_onset
    """, [history_start, end + 2 * DAY])
    return workouts, nights


def group_by_week(rows):
    grouped = defaultdict(list)
    for row in rows:
        grouped[monday(row["day"])].append(row)
    return grouped


def gym_minutes(week, workouts_by_week, nights_by_week):
    """Return minutes, or None when WHOOP recorded nothing at all that week."""
    workouts = workouts_by_week.get(week, [])
    if not workouts and not nights_by_week.get(week):
        return None
    return sum(row["duration"] for row in workouts if is_gym_activity(row["activity"]))


def weekly_metrics(start, first, last, today, workouts_by_week, nights_by_week):
    baseline = defaultdict(list)
    for index in range(1, 5):
        history_week = start - index * WEEK
        if not full_week(history_week, first, last, today):
            continue
        minutes = gym_minutes(history_week, workouts_by_week, nights_by_week)
        if minutes is not None:
            baseline["gym_minutes"].append(minutes)
        for metric, field in NIGHT_METRICS.items():
            values = available_values(nights_by_week[history_week], field)
            if len(values) >= 5:
                baseline[metric].append(median(values))

    complete = full_week(start, first, last, today)
    week_workouts = workouts_by_week[start]
    gym_workouts = [row for row in week_workouts if is_gym_activity(row["activity"])]
    week_nights = nights_by_week[start]
    metrics = {
        "gym_minutes": comparison(
            gym_minutes(start, workouts_by_week, nights_by_week),
            len(gym_workouts), baseline["gym_minutes"], complete,
        ),
    }
    for metric, field in NIGHT_METRICS.items():
        values = available_values(week_nights, field)
        metrics[metric] = comparison(
            median(values) if values else None, len(values), baseline[metric], complete and len(values) >= 5,
        )
    return metrics


def recent_comparison(connection, choices, today=None):
    recent = [week for week in choices if week["complete"]][:COMPARISON_WEEKS]
    if not recent:
        return []
    today = today or current_day()
    first, last = coverage(connection)
    workouts, nights = activity_records(connection, recent[-1]["start"] - 4 * WEEK, recent[0]["end"] + DAY)
    workouts_by_week = group_by_week(workouts)
    nights_by_week = group_by_week(nights)
    result = []
    for week in recent:
        metrics = weekly_metrics(week["start"], first, last, today, workouts_by_week, nights_by_week)
        result.append({**week, "metrics": {key: metrics[key] for key in COMPARISON_METRICS}})
    return result


def weekly_report(connection, start, today=None):
    today = today or current_day()
    first, last = coverage(connection)
    end = start + WEEK
    workouts, nights = activity_records(connection, start - 4 * WEEK, end)
    workouts_by_week = group_by_week(workouts)
    nights_by_week = group_by_week(nights)
    metrics = weekly_metrics(start, first, last, today, workouts_by_week, nights_by_week)

    days = []
    for index in range(7):
        day = start + index * DAY
        sessions = [row for row in workouts_by_week[start] if row["day"] == day]
        for session in sessions:
            following = next((night for night in nights if night["starts_at"] >= session["ends_at"]), None)
            if following and following["starts_at"] - session["ends_at"] <= DAY:
                session["following_sleep"] = following
        days.append({
            "date": day,
            "workouts": [row for row in sessions if not is_running_activity(row["activity"])],
            # Garmin detail clears these on days that already have a Garmin run.
            "whoop_runs": [row for row in sessions if is_running_activity(row["activity"])],
            "nights": [night for night in nights_by_week[start] if night["day"] == day],
        })
    return {
        "start": start, "end": end - DAY, "complete": full_week(start, first, last, today),
        "coverage": {"from": first, "to": last},
        "metrics": metrics, "days": days,
    }


def available_values(rows, field):
    return [row[field] for row in rows if row[field] is not None]


def comparison(value, samples, previous_weeks, comparable):
    reference = median(previous_weeks) if len(previous_weeks) >= 3 else None
    return {
        "value": value,
        "samples": samples,
        "baseline": reference,
        "baseline_weeks": len(previous_weeks),
        "delta": value - reference if comparable and value is not None and reference is not None else None,
    }
