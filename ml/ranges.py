"""Compare ways to size the 80% range: python -m ml.ranges --data daily.csv

Protocol, committed before any result of this comparison was seen. The idea came
from the earlier error analysis on the same data: people with high HRV have
larger errors, yet everyone gets the same width.

- Model: the served ridge on HRV history. Only the range changes.
- Split: unseen people, five folds. Each person starts as a new user, and only
  their own earlier nights may adapt their range.
- Primary measure: interval score, which adds the width and ten times any miss.
  Lower is better, and neither very wide nor very narrow ranges can win.
- Selection: a method replaces the fixed width only if its whole 95% interval
  (resampling people) is better and it covers 75% to 87% of nights. Among those,
  the lowest interval score wins.
- Nights needed: the same nights are scored again with only the latest N errors
  of that person, so that different groups of people are not compared.
"""

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.model_selection import GroupKFold

from backend.forecast import checksum
from backend.forecast_range import RANGE_PATH, SCHEMA_VERSION

from .dataset import DAILY_SHA256, load
from .evaluate import COVERAGE, SEED, HrvModel, people_folds
from .features import build, feature_names

OUTPUT = Path(__file__).with_name("ranges.json")
FIXED = "fixed width"
METHODS = (FIXED, "scaled by level", "quantile model", "own errors after 28 nights", "scaled and personal")
LEVEL = "hrv_mean7"
OWN_WINDOW, OWN_MINIMUM = 56, 28
PRIOR_NIGHTS = (7, 14, 28, 56)
CAPS = (0, 3, 7, 14, 28)
MIN_COVERAGE, MAX_COVERAGE = 0.75, 0.87


def conformal(scores):
    """Return the score that covers 80% of new cases, with the finite-sample step."""
    level = min(1.0, np.ceil((len(scores) + 1) * COVERAGE) / len(scores))
    return float(np.quantile(scores, level, method="higher"))


def blended(population, own, prior):
    """80% quantile of others' and own ratios, where others count as `prior` nights."""
    values = np.concatenate([population, own])
    weights = np.concatenate([np.full(len(population), prior / len(population)), np.ones(len(own))])
    order = np.argsort(values)
    total = np.cumsum(weights[order])
    return float(values[order][np.searchsorted(total, COVERAGE * total[-1])])


def personal_ratios(rows, ratios, population, prior, cap=OWN_WINDOW):
    """Return one width ratio per night from that person's earlier nights only."""
    result = np.empty(len(rows))
    for positions in nights_by_person(rows):
        for number, position in enumerate(positions):
            own = ratios[positions[max(0, number - cap):number]]
            result[position] = blended(population, own, prior)
    return result


def own_widths(rows, errors, fallback):
    """The rule already used on the private dashboard."""
    result = np.full(len(rows), fallback)
    for positions in nights_by_person(rows):
        for number, position in enumerate(positions):
            if number >= OWN_MINIMUM:
                result[position] = conformal(errors[positions[max(0, number - OWN_WINDOW):number]])
    return result


def nights_by_person(rows):
    ordered = rows.reset_index(drop=True).sort_values("date", kind="stable")
    return [group.index.to_numpy() for _, group in ordered.groupby("id")]


def interval_score(actual, low, high):
    miss = np.maximum(low - actual, 0) + np.maximum(actual - high, 0)
    return high - low + 2 / (1 - COVERAGE) * miss


def quantile_models(names, rows, residual):
    return [HistGradientBoostingRegressor(loss="quantile", quantile=quantile, max_iter=100, learning_rate=0.05,
                                          max_leaf_nodes=4, min_samples_leaf=60, early_stopping=False,
                                          random_state=SEED).fit(rows[names], residual)
            for quantile in ((1 - COVERAGE) / 2, (1 + COVERAGE) / 2)]


class Ranges:
    """Fit the served model and every range method on training people only."""

    def fit(self, rows):
        self.model = HrvModel("ridge").fit(rows)
        self.names = feature_names(rows)
        change = (rows["target"] - rows[LEVEL]).to_numpy()
        folds = list(GroupKFold(4).split(rows, groups=rows["id"]))
        residual = np.empty(len(rows))
        for train, test in folds:
            fitted = self.model._fresh().fit(rows[self.names].iloc[train], change[train])
            residual[test] = change[test] - fitted.predict(rows[self.names].iloc[test])
        errors, level = np.abs(residual), rows[LEVEL].to_numpy()
        self.fixed = conformal(errors)
        self.population = errors / level
        self.scaled = conformal(self.population)

        excess = np.empty(len(rows))
        for train, test in folds:
            low, high = (model.predict(rows[self.names].iloc[test])
                         for model in quantile_models(self.names, rows.iloc[train], residual[train]))
            excess[test] = np.maximum(low - residual[test], residual[test] - high)
        self.quantiles = quantile_models(self.names, rows, residual)
        self.widening = conformal(excess)

        def score(prior):
            width = personal_ratios(rows, self.population, self.population, prior) * level
            return interval_score(residual, -width, width).mean()
        self.prior = min(PRIOR_NIGHTS, key=score)
        return self

    def predict(self, rows):
        value, level = self.model.predict(rows), rows[LEVEL].to_numpy()
        errors = np.abs(rows["target"].to_numpy() - value)
        low, high = (model.predict(rows[self.names]) for model in self.quantiles)
        widths = {
            FIXED: self.fixed,
            "scaled by level": self.scaled * level,
            "own errors after 28 nights": own_widths(rows, errors, self.fixed),
            **{f"own {cap}": personal_ratios(rows, errors / level, self.population, self.prior, cap) * level
               for cap in CAPS},
            "scaled and personal": personal_ratios(rows, errors / level, self.population, self.prior) * level,
        }
        bounds = {name: (value - width, value + width) for name, width in widths.items()}
        # Crossed quantiles after a negative correction collapse to one point.
        lower, upper = value + low - self.widening, value + high + self.widening
        bounds["quantile model"] = (np.minimum(lower, upper), np.maximum(lower, upper))
        return bounds


def history_only(rows):
    return rows[["id", "date", "target", *(name for name in feature_names(rows) if name.startswith("hrv_"))]]


def evaluate(rows):
    """Return every night once, as an unseen person, with all ranges."""
    rows = history_only(rows)
    parts, priors = [], []
    for train, test in people_folds(rows):
        held_out = rows.iloc[test].reset_index(drop=True)
        fitted = Ranges().fit(rows.iloc[train].reset_index(drop=True))
        priors.append(fitted.prior)
        part = held_out[["id", "date", "target"]].copy()
        part["earlier"] = part.sort_values("date").groupby("id").cumcount()
        for name, (low, high) in fitted.predict(held_out).items():
            low = np.maximum(low, 0)  # Serving never shows a negative HRV.
            part[f"{name} width"] = high - low
            part[f"{name} covered"] = (part["target"] >= low) & (part["target"] <= high)
            part[f"{name} score"] = interval_score(part["target"].to_numpy(), low, high)
        parts.append(part)
    return pd.concat(parts, ignore_index=True), priors


def score_difference(result, name, reference, repeats=2000):
    """Mean interval score difference; below zero means that `name` is better."""
    gain = result[f"{name} score"] - result[f"{reference} score"]
    people = gain.groupby(result["id"]).agg(["sum", "count"]).to_numpy()
    picks = np.random.default_rng(SEED).integers(len(people), size=(repeats, len(people)))
    totals = people[picks].sum(axis=1)
    low, high = np.quantile(totals[:, 0] / totals[:, 1], [0.025, 0.975])
    return {"difference": float(gain.mean()), "low": float(low), "high": float(high)}


def describe(result, name, reference=FIXED):
    entry = {"interval_score": float(result[f"{name} score"].mean()),
             "coverage": float(result[f"{name} covered"].mean()),
             "mean_width": float(result[f"{name} width"].mean())}
    if name != reference:
        entry["versus_reference"] = score_difference(result, name, reference)
    return entry


def choose(methods):
    """Apply the selection rule from the protocol."""
    better = {name: entry["interval_score"] for name, entry in methods.items()
              if name != FIXED and entry["versus_reference"]["high"] < 0
              and MIN_COVERAGE <= entry["coverage"] <= MAX_COVERAGE}
    return min(better, key=lambda name: better[name]) if better else FIXED


def summarize(result, priors):
    level = pd.qcut(result.groupby("id")["target"].transform("mean"), 3, labels=["low", "middle", "high"])
    long = result[result["earlier"] >= max(CAPS)]
    methods = {name: describe(result, name) for name in METHODS}
    for name, entry in methods.items():
        entry["by_usual_hrv"] = {
            group: {"coverage": float(result.loc[level == group, f"{name} covered"].mean()),
                    "mean_width": float(result.loc[level == group, f"{name} width"].mean())}
            for group in ("low", "middle", "high")}
        person = result.groupby("id")[f"{name} covered"].agg(["mean", "count"])
        person = person.loc[person["count"] >= OWN_MINIMUM, "mean"]
        entry["people_covered_70_to_90"] = {"people": int(person.between(0.7, 0.9).sum()), "of": len(person)}
    return {
        "nights": len(result), "people": int(result["id"].nunique()), "methods": methods,
        "selected": choose(methods), "prior_nights_by_fold": [int(prior) for prior in priors],
        "nights_needed": {"nights": len(long), "people": int(long["id"].nunique()),
                          "own_nights": {str(cap): describe(long, f"own {cap}", "own 0") for cap in CAPS}},
    }


def serving(rows):
    """Fit on all people and return what the public demo needs to size a range."""
    fitted = Ranges().fit(history_only(rows).reset_index(drop=True))
    # 200 evenly spaced quantiles stand for every error of the other people.
    others = np.quantile(fitted.population, (np.arange(200) + 0.5) / 200)
    return {"schema_version": SCHEMA_VERSION, "range_level": COVERAGE, "prior_nights": int(fitted.prior),
            "own_nights": OWN_WINDOW, "others": [round(float(value), 6) for value in others],
            "training": {"sha256": DAILY_SHA256, "nights": len(rows), "people": int(rows["id"].nunique())}}


def rounded(value):
    if isinstance(value, dict):
        return {key: rounded(item) for key, item in value.items()}
    return round(value, 3) if isinstance(value, float) else value


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    parser.add_argument("--serving", type=Path, default=RANGE_PATH, help="File used by the public demo")
    args = parser.parse_args()
    rows = build(load(args.data.expanduser()))
    summary = rounded(summarize(*evaluate(rows)))
    args.output.write_text(json.dumps({"data_sha256": DAILY_SHA256, **summary}, indent=2) + "\n")
    content = serving(rows)
    args.serving.write_text(json.dumps({"sha256": checksum(content), "range": content}, indent=2) + "\n")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
