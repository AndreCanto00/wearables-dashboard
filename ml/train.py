"""Reproduce the published HRV experiment: python -m ml.train --data daily.csv"""

import argparse
import json
from pathlib import Path

import sklearn

from .dataset import DAILY_SHA256, load
from .evaluate import (
    PRIMARY,
    candidates,
    date_folds,
    error_analysis,
    hrv_history_only,
    people_folds,
    predictions,
    summarize,
)
from .features import build, feature_names

OUTPUT = Path(__file__).with_name("results.json")


def choose(later):
    """Prefer a model only when it beats the primary baseline beyond noise."""
    better = {name: later["methods"][name]["mae"] for name in candidates()
              if later["methods"][name]["versus_7_day_mean"]["high"] < 0}
    return min(better, key=lambda name: better[name]) if better else PRIMARY


def run(path):
    rows = build(load(path))
    later, unseen = predictions(rows, date_folds(rows)), predictions(rows, people_folds(rows))
    later_summary = summarize(later)
    best = min(candidates(), key=lambda name: later_summary["methods"][name]["mae"])
    return {
        "data": {"source": "LifeSnaps, doi:10.5281/zenodo.7229547, CC BY 4.0", "sha256": DAILY_SHA256,
                 "nights": len(rows), "people": int(rows["id"].nunique()), "features": len(feature_names(rows))},
        "scikit_learn": sklearn.__version__,
        "selected": choose(later_summary),
        "later_dates": later_summary,
        "unseen_people": summarize(unseen),
        "follow_up_hrv_history_only": {"later_dates": hrv_history_only(rows, date_folds(rows)),
                                       "unseen_people": hrv_history_only(rows, people_folds(rows))},
        "error_analysis_later_dates": {"model": best, "groups": error_analysis(later, best)},
    }


def rounded(value):
    if isinstance(value, dict):
        return {key: rounded(item) for key, item in value.items()}
    return round(value, 3) if isinstance(value, float) else value


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    args = parser.parse_args()
    result = rounded(run(args.data.expanduser()))
    args.output.write_text(json.dumps(result, indent=2) + "\n")
    for split in ("later_dates", "unseen_people"):
        print(f"\n{split}: {result[split]['nights']} nights, {result[split]['people']} people")
        for name, entry in result[split]["methods"].items():
            gap = entry.get("versus_7_day_mean")
            print(f"  {name:18} MAE {entry['mae']:.2f} ms" + (
                f"  vs 7-day mean {gap['difference']:+.2f} [{gap['low']:+.2f}, {gap['high']:+.2f}]" if gap else ""))
    for split, entry in result["follow_up_hrv_history_only"].items():
        gap = entry["full_ridge_versus_this"]
        print(f"\nridge with HRV history only, {split}: MAE {entry['mae']:.2f} ms; "
              f"all signals versus this {gap['difference']:+.2f} [{gap['low']:+.2f}, {gap['high']:+.2f}]")
    print(f"\nselected: {result['selected']}")


if __name__ == "__main__":
    main()
