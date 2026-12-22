"""Load and clean the LifeSnaps daily table (CC BY 4.0, doi:10.5281/zenodo.7229547)."""

import hashlib

import pandas as pd

DAILY_SHA256 = "82c84ee495be4b0ff636a8a44271ffb124e2358d9dd52012b529b897f3d54963"
COLUMNS = {
    "rmssd": "hrv",
    "nremhr": "sleeping_hr",
    "resting_hr": "resting_hr",
    "minutesAsleep": "sleep_minutes",
    "sleep_efficiency": "sleep_efficiency",
    "steps": "steps",
    "very_active_minutes": "very_active",
}
FULLY_SEDENTARY = 1440


def verify(path):
    """Refuse a file other than the one behind the published results."""
    if hashlib.sha256(path.read_bytes()).hexdigest() != DAILY_SHA256:
        raise ValueError("Unexpected LifeSnaps daily file checksum")


def clean(raw):
    """Return one row per person and calendar day, with gaps kept as missing."""
    frame = raw[["id", "date", "sedentary_minutes", *COLUMNS]].rename(columns=COLUMNS)
    frame["date"] = pd.to_datetime(frame["date"])
    if frame.duplicated(["id", "date"]).any():
        raise ValueError("Duplicate person-day")
    # A physiological zero is a failed measurement. A day with 1440 sedentary
    # minutes means that the watch was not worn, not that the person never moved.
    for column in ("hrv", "sleeping_hr", "resting_hr", "sleep_minutes", "sleep_efficiency", "steps"):
        frame[column] = frame[column].where(frame[column] > 0)
    unworn = frame.pop("sedentary_minutes") >= FULLY_SEDENTARY
    frame.loc[unworn, ["steps", "very_active"]] = float("nan")
    days = [
        person.set_index("date").drop(columns="id").asfreq("D").assign(id=identifier)
        for identifier, person in frame.sort_values("date").groupby("id")
    ]
    return pd.concat(days).reset_index()


def load(path):
    verify(path)
    return clean(pd.read_csv(path, low_memory=False))
