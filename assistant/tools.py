"""Read-only metric functions that an assistant may call.

Every number comes from the dashboard's own code. Arguments are checked here,
so a model can neither write data nor reach anything beyond these functions.
"""

from datetime import date
from statistics import median

from backend.forecast_store import current
from backend.garmin import add_running_detail, running_records
from backend.weekly import DAY, activity_records, is_gym_activity, monday, weekly_report, weeks

UNITS = {"run_km": "km", "gym_minutes": "min", "sleep_minutes": "min", "recovery": "%", "hrv": "ms", "resting_hr": "bpm"}
MEANING = {"run_km": "total for the week", "gym_minutes": "total for the week",
           "sleep_minutes": "median minutes per night", "recovery": "median of the daily scores",
           "hrv": "median of the nights", "resting_hr": "median of the nights"}
MAX_WEEKS = 12
MAX_DAYS = 100

METRIC = {"type": "string", "enum": list(UNITS), "description": (
    "run_km: running distance. gym_minutes: strength training time. sleep_minutes: time asleep. "
    "recovery: WHOOP recovery score. hrv: heart rate variability. resting_hr: resting heart rate.")}
DAY_ARGUMENT = {"type": "string", "description": "Calendar day as YYYY-MM-DD"}


def declaration(name, description, **properties):
    return {"name": name, "description": description,
            "parameters": {"type": "object", "properties": properties, "required": list(properties)}}


DECLARATIONS = [
    declaration("weekly_metric", "One metric for one Monday-to-Sunday week: total or median, the usual value from the "
                "previous four weeks, and the difference from it.",
                metric=METRIC, day={**DAY_ARGUMENT, "description": "Any day of the week, as YYYY-MM-DD"}),
    declaration("metric_trend", "One metric over the most recent complete weeks, with the highest and lowest week "
                "and the change from the earlier half to the recent half. Use it for questions about increases or decreases.",
                metric=METRIC, weeks={"type": "integer", "description": f"Number of complete weeks, 2 to {MAX_WEEKS}"}),
    declaration("activities", "Runs or strength sessions between two days, both included: count, totals, and the longest.",
                kind={"type": "string", "enum": ["run", "gym"]}, first_day=DAY_ARGUMENT, last_day=DAY_ARGUMENT),
    declaration("night", "Sleep, recovery, HRV and resting heart rate for the night that ended on one day.",
                wake_day={**DAY_ARGUMENT, "description": "Day of waking up, as YYYY-MM-DD"}),
    declaration("hrv_forecast", "The forecast of HRV for the next night, with its range and method."),
]
NAMES = frozenset(item["name"] for item in DECLARATIONS)


class ToolError(ValueError):
    """A message that is safe and useful to return to the model."""


def rounded(value):
    return None if value is None else round(float(value), 1)


def parse_day(value):
    try:
        day = date.fromisoformat(value)
    except (TypeError, ValueError):
        raise ToolError("Use a real calendar day as YYYY-MM-DD") from None
    if not 2000 <= day.year <= 2100:
        raise ToolError("Use a year from 2000 to 2100")
    return day


class MetricTools:
    def __init__(self, connection, today):
        self.connection, self.today = connection, today
        self.weeks = weeks(connection, today)["weeks"]

    def call(self, name, arguments):
        """Return a JSON-ready result; invalid calls return an error, never raise."""
        expected = next((item["parameters"]["required"] for item in DECLARATIONS if item["name"] == name), None)
        try:
            if expected is None:
                raise ToolError("Unknown function")
            if not isinstance(arguments, dict) or set(arguments) != set(expected):
                raise ToolError(f"Expected exactly these arguments: {', '.join(expected) or 'none'}")
            return getattr(self, name)(**arguments)
        except ToolError as error:
            return {"error": str(error)}

    def _metric(self, metric):
        if not isinstance(metric, str) or metric not in UNITS:
            raise ToolError(f"Unknown metric. Use one of: {', '.join(UNITS)}")
        return UNITS[metric]

    def _week(self, start):
        report = weekly_report(self.connection, start, self.today)
        return add_running_detail(self.connection, report, self.today)

    def _row(self, week, metric):
        value = week["metrics"].get(metric) or {}
        return {"week_start": str(week["start"]), "week_end": str(week["end"]), "complete": week["complete"],
                "value": rounded(value.get("value")), "samples": value.get("samples", 0),
                "usual": rounded(value.get("baseline")), "difference": rounded(value.get("delta"))}

    def weekly_metric(self, metric, day):
        unit, start = self._metric(metric), monday(parse_day(day))
        if start not in {week["start"] for week in self.weeks}:
            return {"metric": metric, "unit": unit, "value": None, "reason": "outside the recorded weeks",
                    "first_week": str(self.weeks[-1]["start"]), "last_week": str(self.weeks[0]["start"])}
        return {"metric": metric, "unit": unit, "meaning": MEANING[metric], **self._row(self._week(start), metric)}

    def metric_trend(self, metric, weeks):
        unit = self._metric(metric)
        if type(weeks) is not int or not 2 <= weeks <= MAX_WEEKS:
            raise ToolError(f"weeks must be a whole number from 2 to {MAX_WEEKS}")
        complete = [week["start"] for week in self.weeks if week["complete"]][:weeks]
        rows = [{key: row[key] for key in ("week_start", "week_end", "value")}
                for row in (self._row(self._week(start), metric) for start in complete)]
        known = [row for row in rows if row["value"] is not None]
        half = len(rows) // 2  # Newest first; a middle week belongs to neither half.
        recent, earlier = ([row["value"] for row in part if row["value"] is not None]
                           for part in (rows[:half], rows[len(rows) - half:]))
        change = median(recent) - median(earlier) if recent and earlier else None
        return {"metric": metric, "unit": unit, "meaning": MEANING[metric], "weeks": rows,
                "typical_recent_half": rounded(median(recent)) if recent else None,
                "typical_earlier_half": rounded(median(earlier)) if earlier else None, "change": rounded(change),
                "highest": max(known, key=lambda row: row["value"], default=None),
                "lowest": min(known, key=lambda row: row["value"], default=None)}

    def activities(self, kind, first_day, last_day):
        first, last = parse_day(first_day), parse_day(last_day)
        if kind not in ("run", "gym"):
            raise ToolError("kind must be run or gym")
        if last < first or (last - first).days >= MAX_DAYS:
            raise ToolError(f"Use a period of 1 to {MAX_DAYS} days, first day first")
        recorded = {"recorded_from": str(self.weeks[-1]["start"]), "recorded_to": str(self.today)}
        if last < self.weeks[-1]["start"] or first > self.today:
            return {"kind": kind, "count": None, "reason": "outside the recorded days", **recorded}
        if kind == "run":
            rows = running_records(self.connection, first, last + DAY)
            items = [{"day": str(row["day"]), "km": rounded((row["distance_meters"] or 0) / 1000),
                      "minutes": rounded((row["duration_seconds"] or 0) / 60)} for row in rows]
            total = {"total_km": rounded(sum((row["distance_meters"] or 0) for row in rows) / 1000)}
            minutes = sum((row["duration_seconds"] or 0) for row in rows) / 60
            longest = max(items, key=lambda item: item["km"], default=None)
        else:
            workouts, _ = activity_records(self.connection, first, last + DAY)
            sessions = [row for row in workouts if is_gym_activity(row["activity"])]
            items = [{"day": str(row["day"]), "minutes": rounded(row["duration"])} for row in sessions]
            minutes = sum(row["duration"] for row in sessions)
            total = {}
            longest = max(items, key=lambda item: item["minutes"], default=None)
        return {"kind": kind, "count": len(items), **total,
                "total_minutes": rounded(minutes), "longest": longest, **recorded}

    def night(self, wake_day):
        day = parse_day(wake_day)
        _, nights = activity_records(self.connection, day, day + DAY)
        row = next((night for night in nights if night["day"] == day), None)
        if row is None:
            return {"wake_day": str(day), "recorded": False}
        return {"wake_day": str(day), "recorded": True, "sleep_minutes": rounded(row["asleep_minutes"]),
                "recovery": rounded(row["recovery"]), "hrv": rounded(row["hrv"]), "resting_hr": rounded(row["resting_hr"]),
                "units": {key: UNITS[key] for key in ("sleep_minutes", "recovery", "hrv", "resting_hr")}}

    def hrv_forecast(self):
        forecast = current(self.connection)
        if forecast is None or forecast["value"] is None:
            return {"value": None, "unit": "ms", "reason": "not enough recent nights"}
        return {"wake_day": str(forecast["target_date"]), "method": forecast["method"], "unit": "ms",
                "value": rounded(forecast["value"]), "low": rounded(forecast["low"]), "high": rounded(forecast["high"])}
