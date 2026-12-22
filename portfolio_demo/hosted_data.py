"""Rolling synthetic records for the hosted demo.

Each day depends only on its date, so a rebuild gives the same history and the
daily job only adds a night. Nothing here comes from a real person.
"""

import json
import random
from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from backend.read_model import build_database
from backend.whoop_api_identity import COLLECTIONS
from backend.whoop_api_projection import parse_travel
from backend.whoop_api_window import apply_complete_window, empty_state

ROME, TOKYO = ZoneInfo("Europe/Rome"), ZoneInfo("Asia/Tokyo")
DAY = timedelta(days=1)
HISTORY_DAYS = 182
MEMORY = 20


def generator(day, name):
    return random.Random(f"synthetic-{name}-{day.isoformat()}")


def nightly_hrv(day):
    """Return HRV with slow drift: recent shocks fade instead of vanishing."""
    drift = sum(0.6 ** lag * generator(day - lag * DAY, "drift").gauss(0, 4) for lag in range(MEMORY))
    return round(62 + drift + generator(day, "hrv").gauss(0, 5), 1)


def away(day):
    """One Monday-to-Sunday trip every 12 weeks."""
    return (day.toordinal() - 1) // 7 % 12 == 4


def local(day, hour, minute=0):
    return datetime.combine(day, time(hour, minute), TOKYO if away(day) else ROME)


def trips(start, end):
    """Return the travel setting: Sunday evening before the trip to its last evening."""
    periods, day = [], start - start.weekday() * DAY
    while day <= end:
        if away(day):
            periods.append({
                "from": stamp(datetime.combine(day - DAY, time(20), TOKYO)),
                "to": stamp(datetime.combine(day + 6 * DAY, time(20), ROME)), "timezone": "Asia/Tokyo",
            })
        day += 7 * DAY
    return periods


def stamp(moment):
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def interval(start, end):
    offset = start.strftime("%z")
    return {"start": stamp(start), "end": stamp(end), "timezone_offset": f"{offset[:3]}:{offset[3:]}"}


def activities(day):
    """Return (sport, start, minutes, km) for one day; some sessions are skipped."""
    chance = generator(day, "training")
    if chance.random() < 0.15:
        return []
    if day.weekday() in (1, 3, 5):
        km = round(chance.uniform(5, 8) + (4 if day.weekday() == 5 else 0), 1)
        return [("running", local(day, 18), round(km * chance.uniform(5.2, 5.9)), km)]
    if day.weekday() in (0, 2):
        return [("weightlifting", local(day, 18), chance.randint(50, 75), None)]
    return []


def records(today):
    """Return WHOOP-shaped responses and Garmin rows up to this morning."""
    raw: dict[str, list] = {kind: [] for kind in COLLECTIONS}
    garmin: list[tuple] = []
    start = today - HISTORY_DAYS * DAY
    start -= start.weekday() * DAY
    for index in range((today - start).days + 1):
        day = start + index * DAY
        chance, cycle, wake = generator(day, "sleep"), f"cycle-{day}", local(day, 7)
        end = wake + timedelta(hours=1) if day == today else local(day + DAY, 7)
        raw["cycles"].append({"id": cycle, **interval(wake, end)})
        # About one night in 16 is missing, as when the strap is not worn.
        if chance.random() >= 0.06:
            asleep, hrv = chance.gauss(430, 35), nightly_hrv(day)
            raw["sleeps"].append({
                "id": f"sleep-{day}", "cycle_id": cycle, "nap": False,
                **interval(wake - timedelta(minutes=round(asleep) + 40), wake),
                "score": {"stage_summary": {"total_light_sleep_time_milli": round(asleep) * 60_000}},
            })
            raw["recovery"].append({
                "cycle_id": cycle, "sleep_id": f"sleep-{day}", "score_state": "SCORED",
                "score": {"recovery_score": max(5, min(98, round(65 + (hrv - 62) * 2))),
                          "hrv_rmssd_milli": hrv, "resting_heart_rate": round(55 - (hrv - 62) / 6)},
            })
        if day == today:
            continue
        for sport, begins, minutes, km in activities(day):
            raw["workouts"].append({
                "id": f"{sport}-{day}", "cycle_id": cycle, "sport_name": sport, "score": {"strain": 10},
                **interval(begins, begins + timedelta(minutes=minutes)),
            })
            if km:
                garmin.append((day.toordinal(), "running", "RUNNING", begins.replace(tzinfo=None),
                               begins.astimezone(timezone.utc), minutes * 60.0, km * 1000,
                               float(chance.randint(138, 156))))
    return raw, garmin


def build(path, today):
    raw, garmin = records(today)
    state = apply_complete_window(empty_state(), raw, end_utc=stamp(local(today, 9)),
                                  complete={kind: True for kind in COLLECTIONS})
    travel = parse_travel(json.dumps(trips(today - (HISTORY_DAYS + 7) * DAY, today)))
    build_database(path, garmin, state, garmin_cursor=today, travel=travel)
