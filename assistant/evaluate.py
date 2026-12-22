"""Measure an assistant on the synthetic questions: python -m assistant.evaluate

`--model gemini` needs ASSISTANT_PROJECT and ASSISTANT_ACCESS_TOKEN and costs money.
"""

import argparse
import json
import os
import tempfile
import time
from collections import defaultdict
from statistics import median, quantiles

from backend.storage import connect
from backend.weekly import monday

from . import gemini
from .agent import ask
from .dataset import TODAY, build_database, questions
from .rules import Rules
from .tools import MetricTools, parse_day

TOLERANCE = 0.11  # Results are rounded to one decimal, sometimes twice.


def same_call(item, call):
    """Compare arguments by meaning: any day of the right week is correct."""
    name, arguments = call
    if name != item["tool"] or not isinstance(arguments, dict):
        return False
    given = dict(arguments)
    if name == "weekly_metric":
        try:
            given["week"] = str(monday(parse_day(given.pop("day", None))))
        except ValueError:
            return False
    return given == item["arguments"]


def score(item, result):
    status = result.status == item["status"]
    value = item["value"] is None or bool(result.values and abs(result.values[0] - item["value"]) <= TOLERANCE)
    return {
        "id": item["id"], "category": item["category"], "expected": item["status"], "given": result.status,
        "tool": None if item["tool"] is None else any(same_call(item, call) for call in result.calls),
        "correct": status and value, "problem": result.problem,
        "wrong_number": result.status == "answered" and not (status and value),
    }


def share(rows, key="correct"):
    return round(sum(bool(row[key]) for row in rows) / len(rows), 3) if rows else None


def summarize(rows, seconds, usage):
    groups = defaultdict(list)
    for row in rows:
        groups[row["category"]].append(row)
    answerable = [row for row in rows if row["expected"] == "answered"]
    refusable = [row for row in rows if row["expected"] != "answered"]
    return {
        "questions": len(rows), "correct": share(rows), "right_function_and_arguments":
            share([row for row in rows if row["tool"] is not None], "tool"),
        "right_number": share(answerable), "right_refusal": share(refusable),
        # The most harmful outcome: a confident number that is wrong or should not exist.
        "wrong_number_shown": sum(row["wrong_number"] for row in rows),
        "by_category": {name: {"questions": len(group), "correct": share(group)} for name, group in groups.items()},
        "latency_seconds": {"median": round(median(seconds), 3), "p95": round(quantiles(seconds, n=20)[18], 3)},
        "tokens": usage,
    }


def evaluate(model, items, tools, max_cost=None):
    rows, seconds, usage = [], [], {"input_tokens": 0, "output_tokens": 0, "turns": 0}
    for item in items:
        started = time.perf_counter()
        result = ask(item["question"], model, tools)
        seconds.append(time.perf_counter() - started)
        rows.append(score(item, result))
        for key in usage:
            usage[key] += result.usage[key]
        if max_cost is not None and gemini.cost(usage) > max_cost:
            raise SystemExit(f"Stopped after {len(rows)} questions: the cost limit was reached")
    return summarize(rows, seconds, usage), rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", choices=("development", "test"), default="development")
    parser.add_argument("--model", choices=("rules", "gemini"), default="rules")
    parser.add_argument("--thinking", choices=("MINIMAL", "LOW", "MEDIUM"), default="LOW")
    parser.add_argument("--max-cost", type=float, default=0.5, help="stop above this many USD")
    parser.add_argument("--show-errors", action="store_true")
    args = parser.parse_args()
    model = Rules() if args.model == "rules" else gemini.Gemini(
        os.environ["ASSISTANT_PROJECT"], os.environ["ASSISTANT_ACCESS_TOKEN"], args.thinking)
    with tempfile.TemporaryDirectory(prefix="assistant-") as folder:
        path, forecast = build_database(folder)
        items = [item for item in questions(forecast) if item["split"] == args.split]
        with connect(path, read_only=True) as connection:
            summary, rows = evaluate(model, items, MetricTools(connection, TODAY), args.max_cost)
    if args.model == "gemini":
        summary["cost_usd"] = round(gemini.cost(summary["tokens"]), 4)
    print(json.dumps(summary, indent=2))
    if args.show_errors:
        texts = {item["id"]: item for item in items}
        for row in rows:
            if not row["correct"]:
                print(row, texts[row["id"]]["question"], texts[row["id"]]["value"])


if __name__ == "__main__":
    main()
