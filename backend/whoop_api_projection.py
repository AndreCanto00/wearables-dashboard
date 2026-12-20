"""Project canonical API records into the dashboard's existing WHOOP columns.

CSV wall times are presentation hints for uniquely matched historical records.
Measurements and record membership always come from the API snapshot.
"""

from datetime import datetime
from zoneinfo import ZoneInfo

from .whoop_history_match import match_history

ROME = ZoneInfo("Europe/Rome")


def _local(instant):
    return datetime.fromisoformat(instant).astimezone(ROME).replace(tzinfo=None)


def _timezone(instant):
    offset = datetime.fromisoformat(instant).astimezone(ROME).strftime("%z")
    return f"UTC{offset[:3]}:{offset[3:]}"


def _matched_times(api_rows, csv_rows, offset_index):
    pairs = match_history(
        api_rows.values(), csv_rows, csv_offset_index=offset_index,
        allow_csv_unmatched=True,
    )[0]
    return {api_id: csv_rows[index] for index, api_id in pairs.items()}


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


def project_api_to_dashboard(state, csv_batch):
    """Return API-only values in legacy table shapes, with stable local display times."""
    records = state["records"]
    cycles = records["cycles"]
    csv_cycles = csv_batch["cycles"] if csv_batch else []
    csv_sleeps = csv_batch["sleeps"] if csv_batch else []
    csv_workouts = csv_batch["workouts"] if csv_batch else []

    cycle_csv = {(row[0], row[1].removeprefix("UTC").replace("Z", "+00:00")): row
                 for row in csv_cycles}
    cycle_keys = {}
    for api_id, cycle in cycles.items():
        key = (datetime.fromisoformat(cycle["start_local_api"]).replace(microsecond=0),
               cycle["api_offset"])
        old = cycle_csv.get(key)
        cycle_keys[api_id] = (old[0], old[1]) if old else (
            _local(cycle["start_utc"]), _timezone(cycle["start_utc"]),
        )

    sleep_csv = _matched_times(
        records["sleeps"], [(row[2], row[3], row[1]) for row in csv_sleeps], 2,
    )
    sleep_times = {}
    sleeps = []
    for api_id, sleep in records["sleeps"].items():
        if sleep["cycle_api_id"] not in cycle_keys:
            raise ValueError("API sleep has no cycle")
        old = sleep_csv.get(api_id)
        start, end = (old[0], old[1]) if old else (
            _local(sleep["start_utc"]), _local(sleep["end_utc"]),
        )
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
                           _local(cycle["end_utc"]) if cycle["end_utc"] else None,
                           main_sleep[0] if main_sleep else None,
                           main_sleep[1] if main_sleep else None,
                           rec["recovery"] if rec else None,
                           rec["hrv_ms"] if rec else None,
                           rec["resting_hr"] if rec else None))

    workout_csv = _matched_times(
        records["workouts"], [(row[2], row[3], row[1], row[0]) for row in csv_workouts], 2,
    )
    workouts = []
    for api_id, workout in records["workouts"].items():
        old = workout_csv.get(api_id)
        start, end = (old[0], old[1]) if old else (
            _local(workout["start_utc"]), _local(workout["end_utc"]),
        )
        cycle_id = workout["cycle_api_id"] or _cycle_for_workout(workout, cycles)
        if cycle_id in cycle_keys:
            cycle_key = cycle_keys[cycle_id]
        else:
            cycle_key = (start, _timezone(workout["start_utc"]))
        workouts.append((*cycle_key, start, end, workout["activity"],
                         workout["duration_minutes"], workout["strain"]))

    for kind, rows, key_size in (("cycles", cycle_rows, 2),
                                 ("sleeps", sleeps, 4), ("workouts", workouts, 5)):
        if len({row[:key_size] for row in rows}) != len(rows):
            raise ValueError(f"Nonunique WHOOP {kind} projection")
    return {"cycles": cycle_rows, "sleeps": sleeps, "workouts": workouts}
