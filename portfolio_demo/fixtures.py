"""Synthetic WHOOP API responses and independently declared evaluation cases."""

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path

from backend.read_model import build_database
from backend.whoop_api_identity import COLLECTIONS
from backend.whoop_api_window import apply_complete_window, empty_state

FIRST_WEEK = date(2026, 1, 5)
FOCUS_WEEK = date(2026, 2, 2)
EVALUATION_DAY = date(2026, 2, 9)


@dataclass(frozen=True)
class Case:
    name: str
    gym: int
    sleep: int
    recovery: int
    expected_lead: str
    nights: int = 7
    recorded_days: int = 7


# The four reference weeks always have 120 min of gym, 420 min of sleep and 65% recovery.
# Each expected lead is a rubric label, independent of the SQL and the model.
CASES = (
    Case("stable-week", 120, 420, 65, "stable"),
    Case("more-gym", 190, 421, 66, "gym"),
    Case("less-sleep", 130, 365, 64, "sleep"),
    Case("low-recovery", 125, 423, 43, "recovery"),
    Case("rest-and-recovery", 105, 432, 86, "recovery"),
    Case("more-sleep", 119, 475, 67, "sleep"),
    Case("no-gym", 0, 420, 66, "gym"),
    Case("gym-and-sleep", 160, 360, 65, "sleep"),
    Case("gym-and-recovery", 210, 424, 52, "gym"),
    Case("four-nights", 210, 380, 50, "coverage", nights=4),
    Case("partial-week", 80, 405, 55, "coverage", nights=3, recorded_days=3),
    Case("small-changes", 130, 415, 67, "stable"),
)


OFFSET = timedelta(hours=1)  # Every fixture date falls in Italian winter time.


def instant(local):
    return (local - OFFSET).replace(tzinfo=timezone.utc).isoformat().replace("+00:00", "Z")


def interval(start, end):
    return {"start": instant(start), "end": instant(end), "timezone_offset": "+01:00"}


def workout(identifier, cycle, start, minutes, name, strain=9):
    return {
        "id": identifier, "cycle_id": cycle, "sport_name": name, "score": {"strain": strain},
        **interval(start, start + timedelta(minutes=minutes)),
    }


def whoop_responses(case):
    """Return one complete batch in the WHOOP v2 response format."""
    raw: dict[str, list] = {kind: [] for kind in COLLECTIONS}
    for week_index in range(5):
        focus = week_index == 4
        gym, asleep, recovery = (case.gym, case.sleep, case.recovery) if focus else (120, 420, 65)
        nights = case.nights if focus else 7
        recorded_days = case.recorded_days if focus else 7
        for day_index in range(recorded_days):
            day = FIRST_WEEK + timedelta(weeks=week_index, days=day_index)
            cycle = f"cycle-{day}"
            wake = datetime.combine(day, time(7))
            raw["cycles"].append({"id": cycle, **interval(wake, wake + timedelta(days=1))})
            if day_index < nights:
                raw["sleeps"].append({
                    "id": f"sleep-{day}", "cycle_id": cycle, "nap": False,
                    **interval(wake - timedelta(hours=8), wake),
                    "score": {"stage_summary": {"total_light_sleep_time_milli": asleep * 60_000}},
                })
                raw["recovery"].append({
                    "cycle_id": cycle, "sleep_id": f"sleep-{day}", "score_state": "SCORED",
                    "score": {"recovery_score": recovery, "hrv_rmssd_milli": 65, "resting_heart_rate": 55},
                })
            if day_index in (0, 2) and gym:
                length = gym // 2 if day_index == 0 else gym - gym // 2
                raw["workouts"].append(workout(
                    f"gym-{day}", cycle, datetime.combine(day, time(16)), length, "weightlifting"))
    return raw


def whoop_state(raw):
    """Run the responses through the same normalization as the cloud sync."""
    return apply_complete_window(
        empty_state(), raw, end_utc="2026-02-09T00:00:00Z",
        complete={kind: True for kind in COLLECTIONS},
    )


def build_case(case, output: Path):
    database = output / "db" / f"{case.name}.duckdb"
    database.parent.mkdir(parents=True, exist_ok=True)
    database.unlink(missing_ok=True)
    build_database(database, [], whoop_state(whoop_responses(case)))
    return database
