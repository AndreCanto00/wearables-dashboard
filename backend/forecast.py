"""Next-night HRV forecast in plain Python, with the 7-day mean as fallback.

The model file holds ridge coefficients as checked JSON, so serving needs
neither scikit-learn nor code execution from a model file.
"""

import hashlib
import json
import math
from datetime import timedelta
from pathlib import Path
from statistics import fmean, stdev

MODEL_PATH = Path(__file__).with_name("models") / "hrv_ridge.json"
SCHEMA_VERSION = 1
FEATURES = ("hrv_lag1", "hrv_mean7", "hrv_change", "hrv_last", "hrv_sd7", "hrv_nights7",
            "hrv_past_mean", "hrv_trend")
WINDOW = 7
MIN_NIGHTS = 3
DAY = timedelta(days=1)


class ModelError(ValueError):
    """The model file must not be used."""


def checksum(content):
    canonical = json.dumps(content, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(canonical.encode()).hexdigest()


def load_model(path=MODEL_PATH):
    """Return validated model content plus a short version taken from its checksum."""
    try:
        document = json.loads(Path(path).read_text(encoding="utf-8"))
        content = document["model"]
        if checksum(content) != document["sha256"]:
            raise ModelError("checksum mismatch")
        if content["schema_version"] != SCHEMA_VERSION or tuple(content["features"]) != FEATURES:
            raise ModelError("unsupported schema")
        for name in ("median", "mean", "scale", "coefficient"):
            values = content[name]
            if len(values) != len(FEATURES) or not all(_finite(value) for value in values):
                raise ModelError(f"invalid {name}")
        low, high = content["hrv_range"]
        if not (_finite(content["intercept"]) and _finite(content["half_width"]) and _finite(low) and _finite(high)
                and content["half_width"] > 0 and min(content["scale"]) > 0 and 0 < low < high):
            raise ModelError("invalid parameters")
    except ModelError:
        raise
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise ModelError(f"unreadable model: {type(error).__name__}") from None
    return {**content, "version": document["sha256"][:12]}


def _finite(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def features(history, target):
    """Compute model inputs from {wake-up day: HRV}, using days before `target` only."""
    past = {day: value for day, value in history.items() if day < target and value is not None and value > 0}
    recent = [past.get(target - offset * DAY) for offset in range(1, WINDOW + 1)]
    known = [value for value in recent if value is not None]
    mean7 = fmean(known) if known else None
    past_mean = fmean(past[day] for day in sorted(past)) if past else None
    return {
        "hrv_lag1": recent[0],
        "hrv_mean7": mean7,
        "hrv_change": recent[0] - mean7 if recent[0] is not None else None,
        "hrv_last": known[0] if known else None,
        "hrv_sd7": stdev(known) if len(known) >= MIN_NIGHTS else None,
        "hrv_nights7": len(known),
        "hrv_past_mean": past_mean,
        "hrv_trend": mean7 - past_mean if mean7 is not None and past_mean is not None else None,
    }


def apply_model(model, inputs):
    values = [model["median"][index] if inputs[name] is None else inputs[name]
              for index, name in enumerate(FEATURES)]
    change = model["intercept"] + sum(
        weight * (value - mean) / scale
        for weight, value, mean, scale in zip(model["coefficient"], values, model["mean"], model["scale"], strict=True)
    )
    return inputs["hrv_mean7"] + change


def forecast(history, target, load=None, *, recent_error=False, half_width=None, width_ratio=None, range_nights=None):
    """Return one forecast. Any doubt about the model falls back to the 7-day mean.

    `load` returns a validated model; without it only the mean is used.
    `half_width` replaces the range width that comes with the model. `width_ratio`
    does so relative to the 7-day mean, and `range_nights` says how many of the
    person's own nights it uses.
    """
    inputs = features(history, target)
    result = {
        "target_date": target, "method": "none", "reason": None, "value": None, "low": None, "high": None,
        "baseline": None, "model_value": None, "model_half_width": None, "model_version": None, "range_nights": None,
        "nights": inputs["hrv_nights7"],
    }
    if inputs["hrv_nights7"] < MIN_NIGHTS:
        return {**result, "reason": "not_enough_nights"}
    baseline = inputs["hrv_mean7"]
    result.update(method="baseline", value=baseline, baseline=baseline)
    if load is None:
        return result
    try:
        model = load()
    except ModelError:
        return {**result, "reason": "invalid_model"}
    result["model_version"] = model["version"]
    low, high = model["hrv_range"]
    if not all(low <= inputs[name] <= high for name in ("hrv_mean7", "hrv_last", "hrv_past_mean")):
        return {**result, "reason": "outside_training_range"}
    value = apply_model(model, inputs)
    if not math.isfinite(value) or value <= 0:
        return {**result, "reason": "invalid_prediction"}
    # Kept even when the mean is served, so that a paused model can recover.
    if width_ratio is not None:
        half_width = width_ratio * baseline
        result["range_nights"] = range_nights
    half_width = half_width or model["half_width"]
    result.update(model_value=value, model_half_width=half_width)
    if recent_error:
        return {**result, "reason": "recent_error"}
    return {**result, "method": "model", "value": value,
            "low": max(0.0, value - half_width), "high": value + half_width}
