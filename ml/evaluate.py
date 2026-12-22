"""Evaluation protocol, fixed before any model result was seen.

- Later dates: train on nights before a cutoff, test on the next four weeks.
- Unseen people: five folds in which no person is in both train and test.
- Tuning and interval calibration use training people or dates only.
- Primary comparison: mean absolute error against the 7-day mean, with a 95%
  interval from resampling people, because nights of one person are related.
"""

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.impute import SimpleImputer
from sklearn.linear_model import Ridge
from sklearn.model_selection import GridSearchCV, GroupKFold
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from .features import BASELINES, feature_names

SEED = 7
ANCHOR = "hrv_mean7"
PRIMARY = "7-day mean"
COVERAGE = 0.8
TEST_DAYS = 28
MIN_TRAIN, MIN_TEST = 300, 50


def candidates():
    return {
        "ridge": (
            make_pipeline(SimpleImputer(strategy="median"), StandardScaler(), Ridge()),
            {"ridge__alpha": [1, 10, 100, 1000]},
        ),
        "gradient boosting": (
            HistGradientBoostingRegressor(loss="absolute_error", max_iter=150, learning_rate=0.05,
                                          early_stopping=False, random_state=SEED),
            {"max_leaf_nodes": [4, 8], "min_samples_leaf": [20, 60]},
        ),
    }


class HrvModel:
    """Predict the change from a person's 7-day mean, with a calibrated range."""

    def __init__(self, name):
        self.estimator, self.grid = candidates()[name]

    def fit(self, rows):
        self.names = feature_names(rows)
        change = rows["target"] - rows[ANCHOR]
        search = GridSearchCV(self.estimator, self.grid, scoring="neg_mean_absolute_error",
                              cv=GroupKFold(4))
        search.fit(rows[self.names], change, groups=rows["id"])
        self.model, self.params = search.best_estimator_, search.best_params_
        # Out-of-fold errors on unseen people give an honest range width.
        errors = np.concatenate([
            np.abs(change.iloc[test] - self._fresh().fit(rows[self.names].iloc[train], change.iloc[train])
                   .predict(rows[self.names].iloc[test]))
            for train, test in GroupKFold(4).split(rows, groups=rows["id"])
        ])
        level = min(1.0, np.ceil((len(errors) + 1) * COVERAGE) / len(errors))
        self.half_width = float(np.quantile(errors, level, method="higher"))
        return self

    def _fresh(self):
        from sklearn.base import clone
        return clone(self.model)

    def predict(self, rows):
        return rows[ANCHOR].to_numpy() + self.model.predict(rows[self.names])


def date_folds(rows):
    cutoff, end = rows["date"].min() + pd.Timedelta(TEST_DAYS, unit="D"), rows["date"].max()
    while cutoff <= end:
        train = rows["date"] < cutoff
        test = (rows["date"] >= cutoff) & (rows["date"] < cutoff + pd.Timedelta(TEST_DAYS, unit="D"))
        if train.sum() >= MIN_TRAIN and test.sum() >= MIN_TEST:
            yield np.flatnonzero(train), np.flatnonzero(test)
        cutoff += pd.Timedelta(TEST_DAYS, unit="D")


def people_folds(rows):
    return GroupKFold(5).split(rows, groups=rows["id"])


def predictions(rows, folds, models=("ridge", "gradient boosting")):
    """Return every test night once, with all baseline and model predictions."""
    parts = []
    for number, (train, test) in enumerate(folds):
        held_out = rows.iloc[test]
        part = held_out[["id", "date", "target", "hrv_nights7"]].assign(fold=number)
        for label, column in BASELINES.items():
            part[label] = held_out[column]
        for name in models:
            model = HrvModel(name).fit(rows.iloc[train])
            part[name] = model.predict(held_out)
            part[f"{name} half width"] = model.half_width
        parts.append(part)
    return pd.concat(parts, ignore_index=True)


def difference_interval(result, name, reference=PRIMARY, repeats=2000):
    """MAE(name) - MAE(reference); below zero means that `name` is better."""
    gain = (result[name] - result["target"]).abs() - (result[reference] - result["target"]).abs()
    people = gain.groupby(result["id"]).agg(["sum", "count"]).to_numpy()
    picks = np.random.default_rng(SEED).integers(len(people), size=(repeats, len(people)))
    totals = people[picks].sum(axis=1)
    low, high = np.quantile(totals[:, 0] / totals[:, 1], [0.025, 0.975])
    return {"difference": float(gain.mean()), "low": float(low), "high": float(high)}


def summarize(result, models=("ridge", "gradient boosting")):
    summary: dict = {"nights": len(result), "people": int(result["id"].nunique()),
               "folds": int(result["fold"].nunique()), "methods": {}}
    for name in (*BASELINES, *models):
        error = (result[name] - result["target"]).abs()
        entry = {"mae": float(error.mean()), "median_error": float(error.median())}
        if name != PRIMARY:
            entry["versus_7_day_mean"] = difference_interval(result, name)
        if name in models:
            entry["interval_coverage"] = float((error <= result[f"{name} half width"]).mean())
            entry["interval_half_width"] = float(result[f"{name} half width"].mean())
        summary["methods"][name] = entry
    return summary


def hrv_history_only(rows, folds):
    """Follow-up check, added after the first results: ridge without other signals."""
    folds = list(folds)
    hrv = [name for name in feature_names(rows) if name.startswith("hrv_")]
    result = predictions(rows, folds, models=("ridge",))
    reduced = predictions(rows[["id", "date", "target", *hrv]], folds, models=("ridge",))
    result["HRV history only"] = reduced["ridge"]
    served = summarize(reduced, models=("ridge",))["methods"]["ridge"]
    return {**served,
            "full_ridge_versus_this": difference_interval(result, "ridge", "HRV history only")}


def error_analysis(result, name):
    """Where the chosen method and the primary baseline fail."""
    level = pd.qcut(result.groupby("id")["target"].transform("mean"), 3, labels=["low", "middle", "high"])
    drop = result["target"] - result[PRIMARY]
    spread = drop.abs().quantile(0.9)
    groups = {
        "usual HRV: low": level == "low", "usual HRV: middle": level == "middle", "usual HRV: high": level == "high",
        "3-4 recent nights": result["hrv_nights7"] <= 4, "5-7 recent nights": result["hrv_nights7"] >= 5,
        "largest drops (10% most unusual nights)": drop <= -spread,
        "largest rises (10% most unusual nights)": drop >= spread,
    }
    return {
        label: {"nights": int(mask.sum()),
                **{method: float((result[method] - result["target"]).abs()[mask].mean()) for method in (PRIMARY, name)}}
        for label, mask in groups.items()
    }
