"""Synthetic checks for the comparison of range methods."""

import json

import numpy as np
import pandas as pd
import pytest

pytest.importorskip("sklearn")

from ml import ranges
from ml.dataset import DAILY_SHA256
from ml.train import OUTPUT as MODEL_RESULTS


def nights(people=20, days=60, seed=3):
    """People whose night-to-night noise is proportional to their HRV level."""
    random = np.random.default_rng(seed)
    frames = []
    for person in range(people):
        level = 20 + 4 * person
        hrv = level * (1 + random.normal(0, 0.12, days))
        frames.append(pd.DataFrame({"id": f"p{person:02}", "date": pd.date_range("2026-01-01", periods=days),
                                    "target": hrv, "hrv_mean7": level * (1 + random.normal(0, 0.04, days))}))
    return pd.concat(frames, ignore_index=True)


def test_blend_starts_at_the_population_and_moves_to_the_person():
    population = np.linspace(0, 1, 1001)
    assert ranges.blended(population, np.array([]), 14) == pytest.approx(0.8, abs=0.002)
    few, many = (ranges.blended(population, np.full(count, 3.0), 14) for count in (2, 56))
    assert 0.8 < few < many == 3.0


def test_a_personal_range_uses_earlier_nights_only():
    rows = nights(people=2, days=40)
    ratios = np.random.default_rng(0).uniform(0, 1, len(rows))
    changed = ratios.copy()
    changed[20:] = 9  # The first person from night 20, and all of the second person.
    population = np.linspace(0, 1, 101)
    before, after = (ranges.personal_ratios(rows, values, population, 7) for values in (ratios, changed))
    assert np.array_equal(before[:21], after[:21])
    assert after[21] > before[21]
    assert after[40] == before[40]
    widths = [ranges.own_widths(rows, values, 5.0) for values in (ratios, changed)]
    assert (widths[0][:28] == 5.0).all() and widths[1][28] == 9


def test_interval_score_adds_width_and_ten_times_the_miss():
    score = ranges.interval_score(np.array([5.0, 12.0, -1.0]), np.zeros(3), np.full(3, 10.0))
    assert score == pytest.approx([10, 30, 20])


def test_scaled_ranges_fix_uneven_coverage():
    summary = ranges.summarize(*ranges.evaluate(nights()))
    fixed, scaled = (summary["methods"][name] for name in ("fixed width", "scaled by level"))
    assert fixed["by_usual_hrv"]["low"]["coverage"] - fixed["by_usual_hrv"]["high"]["coverage"] > 0.15
    assert abs(scaled["by_usual_hrv"]["low"]["coverage"] - scaled["by_usual_hrv"]["high"]["coverage"]) < 0.12
    assert scaled["versus_reference"]["high"] < 0
    assert summary["selected"] != "fixed width"


def test_selection_needs_a_reliable_gain_and_correct_coverage():
    def methods(high, coverage):
        return {"fixed width": {"interval_score": 30.0, "coverage": 0.8},
                "scaled by level": {"interval_score": 25.0, "coverage": coverage, "versus_reference": {"high": high}}}
    assert ranges.choose(methods(-0.1, 0.8)) == "scaled by level"
    assert ranges.choose(methods(0.1, 0.8)) == "fixed width"
    assert ranges.choose(methods(-0.1, 0.7)) == "fixed width"


def test_published_comparison_follows_its_own_rule():
    published = json.loads(ranges.OUTPUT.read_text())
    assert published["data_sha256"] == DAILY_SHA256
    assert published["selected"] == ranges.choose(published["methods"]) == "scaled and personal"


def test_published_comparison_uses_the_served_model():
    fixed = json.loads(ranges.OUTPUT.read_text())["methods"]["fixed width"]
    served = json.loads(MODEL_RESULTS.read_text())["follow_up_hrv_history_only"]["unseen_people"]
    assert fixed["coverage"] == served["interval_coverage"]
    assert fixed["mean_width"] == pytest.approx(2 * served["interval_half_width"], abs=0.02)
