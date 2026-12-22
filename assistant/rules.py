"""Keyword baseline: what a fixed set of rules achieves without a language model."""

import re
from datetime import date, timedelta

from .agent import Turn

METRICS = (("run_km", r"kilomet|running distance"), ("gym_minutes", r"\bgym\b"), ("resting_hr", r"resting heart"),
           ("recovery", r"recovery"), ("hrv", r"\bhrv\b"), ("sleep_minutes", r"sle(ep|pt)"))
MONTHS = {name: number for number, name in enumerate(
    "january february march april may june july august september october november december".split(), 1)}
MONTH = "|".join(MONTHS)


def days(text, today):
    """Return the days named in the text, using the latest matching year."""
    found = [date.fromisoformat(value) for value in re.findall(r"\d{4}-\d{2}-\d{2}", text)]
    for first, last, month, year in re.findall(rf"(?:(\d+) (?:and|to) )?(\d+) ({MONTH})(?: (\d{{4}}))?", text):
        for number in filter(None, (first, last)):
            day = date(int(year or today.year), MONTHS[month], int(number))
            found.append(day if year or day <= today else day.replace(year=today.year - 1))
    whole = re.search(rf"\bin ({MONTH})\b", text)
    if whole and not found:
        start = date(today.year, MONTHS[whole[1]], 1)
        found = [start, (start + timedelta(days=32)).replace(day=1) - timedelta(days=1)]
    return found


class Rules:
    def next_calls(self, question, today, history):
        text = question.casefold()
        if history:
            return Turn([("answer", self.finish(text, history[-1][1][0]))])
        call = self.choose(text, today)
        return Turn([call or ("answer", {"status": "unsupported", "text": "This is not supported.", "values": []})])

    def choose(self, text, today):
        metric = next((name for name, pattern in METRICS if re.search(pattern, text)), None)
        named = days(text, today)
        if re.search(r"forecast|expect|tonight", text) and metric == "hrv":
            return "hrv_forecast", {}
        activity = "run" if re.search(r"\brun", text) else "gym" if re.search(r"strength|gym", text) else None
        if len(named) == 2 and activity:
            return "activities", {"kind": activity, "first_day": str(named[0]), "last_day": str(named[1])}
        count = re.search(r"last (\d+) complete weeks", text)
        if count and metric:
            return "metric_trend", {"metric": metric, "weeks": int(count[1])}
        if "woke up" in text and named and metric:
            return "night", {"wake_day": str(named[0])}
        if metric and "week" in text and (named or "last week" in text):
            return "weekly_metric", {"metric": metric, "day": str(named[0] if named else today - timedelta(days=7))}
        return None

    def finish(self, text, result):
        if "highest" in result:
            row = result["highest" if "highest" in text else "lowest"]
            value = row and row["value"]
        elif "count" in result:
            value = (result["count"] if re.search(r"how many (times|strength sessions)", text)
                     else (result["longest"] or {}).get("km") if "longest" in text
                     else result.get("total_km") if "kilomet" in text else result.get("total_minutes"))
        elif "wake_day" in result and "method" not in result:
            metric = next(name for name, pattern in METRICS if re.search(pattern, text))
            value = result.get(metric)
        else:
            changed = re.search(r"differ|compared", text)
            value = result.get("difference") if changed else result.get("value")
        if value is None:
            return {"status": "no_data", "text": "Nothing was recorded.", "values": []}
        return {"status": "answered", "text": f"The recorded value is {value}.", "values": [value]}
