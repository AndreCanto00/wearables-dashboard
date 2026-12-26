"""Size the 80% range for one person: others' errors first, their own over time.

Errors are divided by the 7-day mean, so that people with different HRV levels
can share them. All other people together count as `prior_nights` nights.
"""

import json
import math
from pathlib import Path

from .forecast import ModelError, checksum

RANGE_PATH = Path(__file__).with_name("models") / "hrv_range.json"
SCHEMA_VERSION = 1


def load_range(path=RANGE_PATH):
    """Return validated content, or raise ModelError so that the fixed width stays."""
    try:
        document = json.loads(Path(path).read_text(encoding="utf-8"))
        content = document["range"]
        if checksum(content) != document["sha256"]:
            raise ModelError("checksum mismatch")
        others = content["others"]
        if (content["schema_version"] != SCHEMA_VERSION or not others or others != sorted(others)
                or not all(isinstance(value, (int, float)) and math.isfinite(value) and value >= 0 for value in others)
                or not 0 < content["range_level"] < 1 or content["prior_nights"] <= 0 or content["own_nights"] < 1):
            raise ModelError("invalid range")
    except ModelError:
        raise
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise ModelError(f"unreadable range: {type(error).__name__}") from None
    return content


def width_ratio(content, own):
    """Return half width / 7-day mean. `own` holds this person's earlier ratios, oldest first."""
    own = own[-content["own_nights"]:]
    share = content["prior_nights"] / len(content["others"])
    weighted = sorted([(value, share) for value in content["others"]] + [(value, 1.0) for value in own])
    goal = content["range_level"] * (content["prior_nights"] + len(own))
    total = 0.0
    for value, weight in weighted:
        total += weight
        if total >= goal - 1e-9:
            return value
    return weighted[-1][0]
