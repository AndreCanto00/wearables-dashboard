"""Issue the next-night HRV forecast for the synthetic demo database.

The job refuses any database without the synthetic marker, so personal data
cannot enter the public demo. The private dashboard calculates its own forecasts.
"""

import argparse
import json
from datetime import date
from pathlib import Path

from .forecast import DAY, MODEL_PATH, load_model
from .forecast_store import hrv_history, issue, monitor
from .storage import connect

MARKER = ".synthetic-only"


def run(database, *, target=None, model_path=MODEL_PATH):
    database = Path(database)
    if not (database.parent / MARKER).is_file():
        raise ValueError("The database is not marked as synthetic")
    with connect(database) as connection:
        history = hrv_history(connection)
        if not history:
            raise ValueError("The database has no HRV")
        target = target or max(history) + DAY
        result = issue(connection, target, lambda: load_model(model_path))
        warnings = monitor(connection, target)["warnings"]
    if result is None:
        return {"status": "already_issued", "target_date": str(target), "warnings": warnings}
    return {"status": "issued", "target_date": str(target), "method": result["method"],
            "reason": result["reason"], "model_version": result["model_version"], "warnings": warnings}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, required=True)
    parser.add_argument("--target", type=date.fromisoformat, help="Night to forecast, by wake-up day")
    args = parser.parse_args()
    try:
        print(json.dumps(run(args.db, target=args.target)))
    except (OSError, ValueError) as error:
        parser.exit(1, json.dumps({"status": "failed", "error": str(error)}) + "\n")


if __name__ == "__main__":
    main()
