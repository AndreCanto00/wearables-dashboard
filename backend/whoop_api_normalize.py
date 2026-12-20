"""Normalize WHOOP v2 responses without I/O or implicit clock corrections."""

import math
import re
from datetime import datetime, timedelta, timezone

from .whoop_api_identity import COLLECTIONS


def identifier(value):
    if isinstance(value, bool) or not isinstance(value, (str, int)) or not str(value):
        raise ValueError("Invalid WHOOP ID")
    return str(value)


def utc_instant(value):
    if not isinstance(value, str):
        raise ValueError("WHOOP timestamp is missing")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise ValueError("Invalid WHOOP timestamp") from None
    if parsed.tzinfo is None:
        raise ValueError("WHOOP timestamp has no timezone")
    return parsed.astimezone(timezone.utc)


def offset(value):
    if not isinstance(value, str) or not re.fullmatch(r"(?:Z|[+-](?:0\d|1[0-4]):[0-5]\d)", value):
        raise ValueError("Invalid WHOOP offset")
    return "+00:00" if value == "Z" else value


def optional_number(value):
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError("WHOOP value is not finite")
    return float(value)


def local_from_utc(instant, utc_offset):
    hours, minutes = map(int, utc_offset[1:].split(":"))
    delta = timedelta(hours=hours, minutes=minutes)
    if utc_offset[0] == "-":
        delta = -delta
    return (instant + delta).replace(tzinfo=None)


def normalize_one(kind, row):
    if kind not in COLLECTIONS or not isinstance(row, dict):
        raise ValueError("Invalid WHOOP collection")
    if kind == "recovery":
        cycle_id = identifier(row.get("cycle_id"))
        result = {"api_id": cycle_id, "cycle_api_id": cycle_id,
                  "sleep_api_id": identifier(row.get("sleep_id"))}
        score = row.get("score") if row.get("score_state") == "SCORED" else None
        score = score or {}
        result.update(
            recovery=optional_number(score.get("recovery_score")),
            hrv_ms=optional_number(score.get("hrv_rmssd_milli")),
            resting_hr=optional_number(score.get("resting_heart_rate")),
        )
        return result

    result = {"api_id": identifier(row.get("id"))}

    start = utc_instant(row.get("start"))
    end = utc_instant(row["end"]) if row.get("end") is not None else None
    if kind != "cycles" and end is None:
        raise ValueError("WHOOP workout end time is missing")
    if end is not None and end < start:
        raise ValueError("WHOOP end precedes start")
    utc_offset = offset(row.get("timezone_offset"))
    result.update(
        start_utc=start.isoformat(),
        end_utc=end.isoformat() if end else None,
        api_offset=utc_offset,
        start_local_api=local_from_utc(start, utc_offset).isoformat(),
        end_local_api=local_from_utc(end, utc_offset).isoformat() if end else None,
    )
    if kind == "sleeps":
        result["cycle_api_id"] = identifier(row.get("cycle_id"))
        if not isinstance(row.get("nap"), bool):
            raise ValueError("Invalid WHOOP nap flag")
        result["nap"] = row["nap"]
        stage = (row.get("score") or {}).get("stage_summary") or {}
        result["asleep_minutes"] = (
            sum(optional_number(stage.get(field)) or 0 for field in (
                "total_light_sleep_time_milli", "total_slow_wave_sleep_time_milli", "total_rem_sleep_time_milli"
            )) / 60000 if stage else None
        )
    elif kind == "workouts":
        result["cycle_api_id"] = identifier(row["cycle_id"]) if row.get("cycle_id") is not None else None
        name = row.get("sport_name")
        if not isinstance(name, str) or not name:
            raise ValueError("WHOOP workout name is missing")
        result["activity"] = name
        result["duration_minutes"] = (end - start).total_seconds() / 60
        result["strain"] = optional_number((row.get("score") or {}).get("strain"))
    return result


def normalize_batch(raw):
    if set(raw) != set(COLLECTIONS):
        raise ValueError("Incomplete WHOOP collections")
    return {kind: [normalize_one(kind, row) for row in raw[kind]] for kind in COLLECTIONS}
