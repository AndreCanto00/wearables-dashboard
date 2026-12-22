"""Project canonical API records into the dashboard's WHOOP tables.

UTC instants are authoritative. They are displayed in Europe/Rome unless they
fall in a configured travel period. The API offset is not used for display:
part of the verified history reports it one hour behind the local clock.
"""

import json
from datetime import datetime
from zoneinfo import ZoneInfo

HOME = ZoneInfo("Europe/Rome")


def _instant(value):
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("Travel instant has no timezone")
    return parsed


def parse_travel(value):
    """Read [{"from": instant, "to": instant, "timezone": name}], end exclusive.

    Instants rather than dates, because a travel day spans two time zones.
    """
    periods: list[tuple[datetime, datetime, ZoneInfo]] = []
    for item in json.loads(value) if value else []:
        first, last = _instant(item["from"]), _instant(item["to"])
        if last <= first or any(first < end and start < last for start, end, _ in periods):
            raise ValueError("Invalid or overlapping travel period")
        periods.append((first, last, ZoneInfo(item["timezone"])))
    return tuple(periods)


def _display(instant, travel):
    parsed = datetime.fromisoformat(instant)
    zone = next((zone for first, last, zone in travel if first <= parsed < last), HOME)
    return parsed.astimezone(zone)


def _local(instant, travel):
    return _display(instant, travel).replace(tzinfo=None)


def _timezone(instant, travel):
    offset = _display(instant, travel).strftime("%z")
    return f"UTC{offset[:3]}:{offset[3:]}"


def _cycle_for_workout(workout, cycles):
    instant = datetime.fromisoformat(workout["start_utc"])
    containing = [cycle for cycle in cycles.values() if
                  datetime.fromisoformat(cycle["start_utc"]) <= instant and
                  (cycle["end_utc"] is None or instant <= datetime.fromisoformat(cycle["end_utc"]))]
    if len(containing) == 1:
        return containing[0]["api_id"]
    earlier = [cycle for cycle in cycles.values() if datetime.fromisoformat(cycle["start_utc"]) <= instant]
    if earlier:
        return max(earlier, key=lambda row: row["start_utc"])["api_id"]
    return None


def project_api_to_dashboard(state, travel=()):
    """Return API values in the dashboard table shapes with local display times."""
    records = state["records"]
    cycles = records["cycles"]
    cycle_keys = {
        api_id: (_local(cycle["start_utc"], travel), _timezone(cycle["start_utc"], travel))
        for api_id, cycle in cycles.items()
    }

    sleep_times = {}
    sleeps = []
    for api_id, sleep in records["sleeps"].items():
        if sleep["cycle_api_id"] not in cycle_keys:
            raise ValueError("API sleep has no cycle")
        start, end = _local(sleep["start_utc"], travel), _local(sleep["end_utc"], travel)
        sleep_times[api_id] = (start, end)
        sleeps.append((*cycle_keys[sleep["cycle_api_id"]], start, end,
                       sleep["asleep_minutes"], sleep["nap"]))

    recovery = {}
    for row in records["recovery"].values():
        if row["cycle_api_id"] not in cycle_keys or row["sleep_api_id"] not in sleep_times:
            raise ValueError("API recovery has no cycle or sleep")
        if row["cycle_api_id"] in recovery:
            raise ValueError("Duplicate API recovery")
        recovery[row["cycle_api_id"]] = row

    cycle_rows = []
    for api_id, cycle in cycles.items():
        rec = recovery.get(api_id)
        main_sleep = sleep_times.get(rec["sleep_api_id"]) if rec else None
        cycle_rows.append((*cycle_keys[api_id],
                           _local(cycle["end_utc"], travel) if cycle["end_utc"] else None,
                           main_sleep[0] if main_sleep else None,
                           main_sleep[1] if main_sleep else None,
                           rec["recovery"] if rec else None,
                           rec["hrv_ms"] if rec else None,
                           rec["resting_hr"] if rec else None))

    workouts = []
    for workout in records["workouts"].values():
        start, end = _local(workout["start_utc"], travel), _local(workout["end_utc"], travel)
        cycle_id = workout["cycle_api_id"] or _cycle_for_workout(workout, cycles)
        if cycle_id in cycle_keys:
            cycle_key = cycle_keys[cycle_id]
        else:
            cycle_key = (start, _timezone(workout["start_utc"], travel))
        workouts.append((*cycle_key, start, end, workout["activity"],
                         workout["duration_minutes"], workout["strain"]))

    for kind, rows, key_size in (("cycles", cycle_rows, 2),
                                 ("sleeps", sleeps, 4), ("workouts", workouts, 5)):
        if len({row[:key_size] for row in rows}) != len(rows):
            raise ValueError(f"Nonunique WHOOP {kind} projection")
    return {"cycles": cycle_rows, "sleeps": sleeps, "workouts": workouts}
