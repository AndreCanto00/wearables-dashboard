"""Features available on the evening before the predicted night.

For a target on day D, every feature uses rows up to D-1 only. This stays valid
whether the source labels a night by its start or by its end.
"""

import pandas as pd

MIN_HISTORY = 3
WINDOW = 7
SIGNALS = ("hrv", "sleeping_hr", "resting_hr", "sleep_minutes", "sleep_efficiency", "steps", "very_active")
BASELINES = {"last value": "hrv_last", "7-day mean": "hrv_mean7", "all past mean": "hrv_past_mean"}


def person_features(person):
    """Expect one person's rows on consecutive calendar days."""
    past = person.shift(1)
    result = pd.DataFrame({"id": person["id"], "date": person["date"], "target": person["hrv"]})
    for signal in SIGNALS:
        window = past[signal].rolling(WINDOW, min_periods=1)
        result[f"{signal}_lag1"] = past[signal]
        result[f"{signal}_mean7"] = window.mean()
        # How unusual yesterday was for this person, independent of their level.
        result[f"{signal}_change"] = past[signal] - window.mean()
    result["hrv_last"] = past["hrv"].ffill(limit=WINDOW - 1)
    result["hrv_sd7"] = past["hrv"].rolling(WINDOW, min_periods=MIN_HISTORY).std()
    result["hrv_nights7"] = past["hrv"].notna().astype(float).rolling(WINDOW, min_periods=1).sum()
    result["hrv_past_mean"] = past["hrv"].expanding().mean()
    result["hrv_trend"] = result["hrv_mean7"] - result["hrv_past_mean"]
    result["weekend"] = (person["date"].dt.dayofweek >= 5).astype(float)
    return result


def build(days):
    """Return rows with a measured target and enough recent HRV history."""
    rows = pd.concat([person_features(person.reset_index(drop=True)) for _, person in days.groupby("id")])
    usable = rows["target"].notna() & (rows["hrv_nights7"] >= MIN_HISTORY)
    return rows[usable].sort_values(["date", "id"]).reset_index(drop=True)


def feature_names(rows):
    return [name for name in rows.columns if name not in ("id", "date", "target")]
