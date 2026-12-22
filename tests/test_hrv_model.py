"""Synthetic checks for leakage, missing data and the evaluation protocol."""

import numpy as np
import pandas as pd
import pytest

pytest.importorskip("sklearn")

from ml import evaluate
from ml.dataset import COLUMNS, clean, verify
from ml.features import build, feature_names, person_features
from ml.train import choose


def raw_days(people=8, days=60, seed=1):
    random = np.random.default_rng(seed)
    frames = []
    for person in range(people):
        frames.append(pd.DataFrame({
            "id": f"p{person}", "date": pd.date_range("2026-01-01", periods=days).strftime("%Y-%m-%d"),
            "sedentary_minutes": 900, "rmssd": 30 + 5 * person + random.normal(0, 4, days),
            "nremhr": random.normal(60, 3, days), "resting_hr": random.normal(62, 2, days),
            "minutesAsleep": random.normal(420, 40, days), "sleep_efficiency": random.normal(93, 2, days),
            "steps": random.normal(8000, 2000, days).clip(100), "very_active_minutes": 20.0,
        }))
    return pd.concat(frames, ignore_index=True)


def test_features_never_use_the_target_day_or_later():
    person = clean(raw_days(people=1))
    before = person_features(person)
    changed = person.copy()
    signals = list(COLUMNS.values())
    changed.loc[30:, signals] = changed.loc[30:, signals] * 10 + 1
    after = person_features(changed)
    names = feature_names(before)
    pd.testing.assert_frame_equal(before.loc[:30, names], after.loc[:30, names])
    assert not before.loc[31, names].equals(after.loc[31, names])


def test_people_do_not_share_history():
    rows = build(clean(raw_days(people=2)))
    first = rows[rows["id"] == "p1"].iloc[0]
    assert first["hrv_nights7"] == 3 and first["date"] == pd.Timestamp("2026-01-04")


def test_missing_days_stay_missing_and_zeros_are_not_measurements():
    raw = raw_days(people=1, days=12).drop(index=5)
    raw.loc[3, "rmssd"] = 0
    raw.loc[4, "sedentary_minutes"] = 1440
    days = clean(raw)
    assert len(days) == 12
    assert np.isnan(days.loc[5, "hrv"]) and np.isnan(days.loc[3, "hrv"]) and np.isnan(days.loc[4, "steps"])
    features = person_features(days)
    assert np.isnan(features.loc[6, "hrv_lag1"]) and features.loc[6, "hrv_last"] == days.loc[4, "hrv"]


def test_duplicate_days_and_changed_files_are_rejected(tmp_path):
    raw = raw_days(people=1, days=5)
    with pytest.raises(ValueError, match="Duplicate"):
        clean(pd.concat([raw, raw.head(1)]))
    path = tmp_path / "daily.csv"
    path.write_text("changed")
    with pytest.raises(ValueError, match="checksum"):
        verify(path)


def test_folds_keep_dates_and_people_apart():
    rows = build(clean(raw_days(people=12, days=120)))
    dated = list(evaluate.date_folds(rows))
    assert dated and all(rows["date"].iloc[a].max() < rows["date"].iloc[b].min() for a, b in dated)
    assert all(not set(rows["id"].iloc[a]) & set(rows["id"].iloc[b]) for a, b in evaluate.people_folds(rows))


def test_model_learns_a_real_signal_and_reports_calibrated_ranges():
    raw = raw_days(people=15, days=80)
    # Many steps lower the next night's HRV by up to 12 ms.
    effect = (raw["steps"] - 8000) / 2000 * -6
    raw["rmssd"] += effect.groupby(raw["id"]).shift(1).fillna(0)
    rows = build(clean(raw))
    result = evaluate.predictions(rows, list(evaluate.people_folds(rows))[:2])
    summary = evaluate.summarize(result)["methods"]["ridge"]
    assert summary["versus_7_day_mean"]["high"] < -0.5
    assert 0.72 <= summary["interval_coverage"] <= 0.88


def test_baseline_is_kept_unless_the_gain_exceeds_noise():
    def summary(high):
        entry = {"mae": 5.0, "versus_7_day_mean": {"high": high}}
        return {"methods": {name: entry for name in evaluate.candidates()}}
    assert choose(summary(0.01)) == evaluate.PRIMARY
    assert choose(summary(-0.01)) in evaluate.candidates()
