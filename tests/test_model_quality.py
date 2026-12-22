"""Release gate: the served model must match its published, good enough results.

The dataset is not in the repository, so this checks the committed evaluation.
`python -m ml.train` recomputes it from the original data.
"""

import json

import pytest

pytest.importorskip("sklearn")

from backend.forecast import MODEL_PATH, load_model
from ml.dataset import DAILY_SHA256
from ml.train import OUTPUT

RESULTS = json.loads(OUTPUT.read_text())
SPLITS = ("later_dates", "unseen_people")


def test_served_model_matches_the_published_evaluation():
    model = load_model(MODEL_PATH)
    assert model["training"]["sha256"] == RESULTS["data"]["sha256"] == DAILY_SHA256
    assert model["training"]["nights"] == RESULTS["data"]["nights"]
    for split in SPLITS:
        assert model["evaluation_mae"][split] == RESULTS["follow_up_hrv_history_only"][split]["mae"]


@pytest.mark.parametrize("split", SPLITS)
def test_served_model_beats_the_7_day_mean_beyond_noise(split):
    served = RESULTS["follow_up_hrv_history_only"][split]
    assert served["mae"] < RESULTS[split]["methods"]["7-day mean"]["mae"]
    assert served["versus_7_day_mean"]["high"] < 0
    assert 0.75 <= served["interval_coverage"] <= 0.87
