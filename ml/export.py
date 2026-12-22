"""Train the HRV-history ridge on all of LifeSnaps and write the serving file.

python -m ml.export --data daily.csv
"""

import argparse
import json
from pathlib import Path

from backend.forecast import FEATURES, MODEL_PATH, SCHEMA_VERSION, checksum, load_model

from .dataset import DAILY_SHA256, load
from .evaluate import COVERAGE, HrvModel
from .features import build
from .train import OUTPUT


def content(rows, results):
    model = HrvModel("ridge").fit(rows[["id", "date", "target", *FEATURES]])
    imputer, scaler, ridge = (step for _, step in model.model.steps)

    def numbers(values):
        return [round(float(value), 10) for value in values]

    return {
        "schema_version": SCHEMA_VERSION,
        "features": list(FEATURES),
        "median": numbers(imputer.statistics_), "mean": numbers(scaler.mean_),
        "scale": numbers(scaler.scale_), "coefficient": numbers(ridge.coef_),
        "intercept": round(float(ridge.intercept_), 10),
        "half_width": round(model.half_width, 10), "range_level": COVERAGE,
        # Serving refuses HRV levels that the training data barely covers.
        "hrv_range": numbers(rows["hrv_mean7"].quantile([0.005, 0.995])),
        "training": {"source": results["data"]["source"], "sha256": DAILY_SHA256,
                     "nights": len(rows), "people": int(rows["id"].nunique()), "alpha": model.params["ridge__alpha"]},
        "evaluation_mae": {split: entry["mae"] for split, entry in results["follow_up_hrv_history_only"].items()},
    }


def write(model, path):
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps({"sha256": checksum(model), "model": model}, indent=2) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=MODEL_PATH)
    args = parser.parse_args()
    rows = build(load(args.data.expanduser()))
    write(content(rows, json.loads(OUTPUT.read_text())), args.output)
    print(f"Model {load_model(args.output)['version']} written to {args.output}")


if __name__ == "__main__":
    main()
