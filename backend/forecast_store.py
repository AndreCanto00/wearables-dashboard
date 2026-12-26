"""Store issued forecasts and monitor them once the real night is measured."""

import math
from datetime import datetime, timezone
from statistics import fmean, stdev

from .forecast import DAY, ModelError, forecast
from .forecast_range import width_ratio
from .storage import insert
from .weekly import records

SCORED_WINDOW = 28
MIN_SCORED = 14
ERROR_TOLERANCE = 1.10
RECENT_DAYS = 14
HISTORY_DAYS = 28
RANGE_LEVEL = 0.8
RANGE_WINDOW = 56
MIN_RANGE_ERRORS = 28
REPLAY_DAYS = HISTORY_DAYS + RANGE_WINDOW
MIN_RECENT_COVERAGE = 0.7
LEVEL_SHIFT_SD = 1.5
MIN_INTERVAL_COVERAGE = 0.6
COLUMNS = ("target_date", "issued_at", "method", "reason", "value", "low", "high", "baseline",
           "model_value", "model_half_width", "model_version", "nights", "range_nights")


def initialize(connection):
    connection.execute("""
        CREATE TABLE IF NOT EXISTS hrv_forecasts (
            target_date DATE PRIMARY KEY, issued_at TIMESTAMPTZ NOT NULL,
            method VARCHAR NOT NULL, reason VARCHAR, value DOUBLE, low DOUBLE, high DOUBLE,
            baseline DOUBLE, model_value DOUBLE, model_half_width DOUBLE,
            model_version VARCHAR, nights INTEGER NOT NULL, range_nights INTEGER
        )
    """)


def has_forecasts(connection):
    return bool(connection.execute(
        "SELECT count(*) FROM information_schema.tables WHERE table_name = 'hrv_forecasts'"
    ).fetchone()[0])


def hrv_history(connection, before=None):
    """Return {wake-up day: HRV}; the latest wake-up wins if a day has two."""
    return dict(connection.execute("""
        SELECT wake_onset::DATE, arg_max(hrv, wake_onset) FROM whoop_cycles
        WHERE hrv > 0 AND wake_onset IS NOT NULL AND (?::DATE IS NULL OR wake_onset::DATE < ?::DATE)
        GROUP BY 1
    """, [before, before]).fetchall())


def scored(connection, before, limit=SCORED_WINDOW):
    """Return recent nights that have a model value and a measured result, newest first."""
    if not has_forecasts(connection):
        return []
    actual = hrv_history(connection, before)
    rows = records(connection, """
        SELECT * FROM hrv_forecasts WHERE target_date < ? AND model_value IS NOT NULL
        ORDER BY target_date DESC
    """, [before])
    return [{**row, "actual": actual[row["target_date"]]}
            for row in rows if row["target_date"] in actual][:limit]


def errors(rows):
    if not rows:
        return None
    return {
        "nights": len(rows),
        "model_mae": fmean(abs(row["model_value"] - row["actual"]) for row in rows),
        "baseline_mae": fmean(abs(row["baseline"] - row["actual"]) for row in rows),
        "interval_coverage": fmean(
            abs(row["model_value"] - row["actual"]) <= row["model_half_width"] for row in rows),
    }


def underperforms(result):
    return bool(result and result["nights"] >= MIN_SCORED
                and result["model_mae"] > result["baseline_mae"] * ERROR_TOLERANCE)


def personal_range(connection, target, load_range):
    """Return the width from this person's issued forecasts, or nothing to keep the fixed one."""
    if load_range is None:
        return {}
    try:
        content = load_range()
    except ModelError:
        return {}
    rows = reversed(scored(connection, target, content["own_nights"]))
    own = [abs(row["model_value"] - row["actual"]) / row["baseline"] for row in rows]
    return {"width_ratio": width_ratio(content, own), "range_nights": len(own)}


def issue(connection, target, load, *, load_range=None, now=None):
    """Issue the forecast for one night. An issued forecast is never rewritten."""
    initialize(connection)
    if connection.execute("SELECT 1 FROM hrv_forecasts WHERE target_date = ?", [target]).fetchone():
        return None
    paused = underperforms(errors(scored(connection, target)))
    result = forecast(hrv_history(connection, target), target, load, recent_error=paused,
                      **personal_range(connection, target, load_range))
    save(connection, [result], now)
    return result


def save(connection, results, now=None):
    issued_at = now or datetime.now(timezone.utc)
    insert(connection, f"hrv_forecasts ({', '.join(COLUMNS)})",
           [[{**row, "issued_at": issued_at}[name] for name in COLUMNS] for row in results])


def recent_half_width(rows):
    """Return the width that held 80% of the latest errors, or None with too few.

    The width that comes with the model reflects other people. One person can be
    much more or less variable, so their own errors decide once there are enough.
    """
    misses = sorted(abs(row["model_value"] - row["actual"]) for row in rows[-RANGE_WINDOW:])
    if len(misses) < MIN_RANGE_ERRORS:
        return None
    return misses[math.ceil((len(misses) + 1) * RANGE_LEVEL) - 1]


def replay(connection, load):
    """Fill an empty table with the next forecast and the recalculated recent ones.

    The private read model is rebuilt from a snapshot and keeps no issued
    forecasts. Each night uses only earlier nights, but with the values known
    today, so later provider corrections are included.
    """
    history = hrv_history(connection)
    if not history:
        return
    initialize(connection)
    target = max(history) + DAY
    results: list[dict] = []
    for offset in range(REPLAY_DAYS, -1, -1):
        night = target - offset * DAY
        known = [{**row, "actual": history[row["target_date"]]} for row in results
                 if row["model_value"] is not None and row["target_date"] in history]
        results.append(forecast(history, night, load, half_width=recent_half_width(known),
                                recent_error=underperforms(errors(known[-SCORED_WINDOW:]))))
    save(connection, results)


def monitor(connection, target):
    """Summarize input and error checks as known before `target`.

    Checks compare a person with their own past. A population drift score would
    always alarm, because one person never matches the spread of many.
    """
    history = hrv_history(connection, target)
    recent = [history[target - offset * DAY] for offset in range(1, RECENT_DAYS + 1)
              if target - offset * DAY in history]
    earlier = [value for day, value in history.items() if day < target - RECENT_DAYS * DAY]
    result = errors(scored(connection, target))
    warnings = []
    if len(recent) < RECENT_DAYS * MIN_RECENT_COVERAGE:
        warnings.append("missing_nights")
    if len(recent) >= 7 and len(earlier) >= 14 and stdev(earlier) > 0:
        if abs(fmean(recent) - fmean(earlier)) > LEVEL_SHIFT_SD * stdev(earlier):
            warnings.append("level_shift")
    if underperforms(result):
        warnings.append("recent_error")
    if result and result["nights"] >= MIN_SCORED and result["interval_coverage"] < MIN_INTERVAL_COVERAGE:
        warnings.append("narrow_range")
    return {"recent_nights": len(recent), "expected_nights": RECENT_DAYS, "errors": result, "warnings": warnings}


def history_before(connection, target):
    """Return the measured HRV and the issued forecast for each night before `target`."""
    first = target - HISTORY_DAYS * DAY
    actual = hrv_history(connection, target)
    issued = {} if not has_forecasts(connection) else {row["target_date"]: row for row in records(connection, """
        SELECT target_date, method, reason, value, low, high FROM hrv_forecasts WHERE target_date >= ? AND target_date < ?
    """, [first, target])}
    days = [first + offset * DAY for offset in range(HISTORY_DAYS)]
    return [{"date": day, "actual": actual.get(day),
             **{key: issued.get(day, {}).get(key) for key in ("method", "reason", "value", "low", "high")}} for day in days]


def current(connection):
    """Return the newest issued forecast, or the plain 7-day mean without a model."""
    if has_forecasts(connection):
        rows = records(connection, "SELECT * FROM hrv_forecasts ORDER BY target_date DESC LIMIT 1", [])
        if rows:
            return {**rows[0], "monitoring": monitor(connection, rows[0]["target_date"]),
                    "history": history_before(connection, rows[0]["target_date"])}
    history = hrv_history(connection)
    if not history:
        return None
    target = max(history) + DAY
    return {**forecast(history, target), "monitoring": None, "history": history_before(connection, target)}
