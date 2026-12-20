"""Build the portfolio demo and benchmark local Ollama against a fixed template."""

import argparse
import json
import math
import platform
from pathlib import Path
from statistics import median
from time import perf_counter_ns

from backend.storage import connect
from backend.weekly import weekly_report

from .fixtures import CASES, EVALUATION_DAY, FOCUS_WEEK, build_case
from .reports import facts_from_week, model_lead, ollama_json, render_report, template_lead, valid_lead
from .showcase import write_showcase


def expected_claims(case):
    complete = case.recorded_days == 7
    comparable_nights = complete and case.nights >= 5
    return {
        "gym": (case.gym, case.gym - 120 if complete else None),
        "sleep": (case.sleep, case.sleep - 420 if comparable_nights else None),
        "recovery": (case.recovery, case.recovery - 65 if comparable_nights else None),
    }


def timed_reports(case, facts, model):
    start = perf_counter_ns()
    template = render_report(facts, template_lead(facts))
    template_ms = (perf_counter_ns() - start) / 1e6

    start = perf_counter_ns()
    choice, usage = model_lead(facts, model)
    fallback = not valid_lead(facts, choice)
    ai = render_report(facts, template_lead(facts) if fallback else choice)
    ai_ms = (perf_counter_ns() - start) / 1e6
    expected = expected_claims(case)

    def evaluate(report, elapsed_ms):
        correct = sum(expected.get(claim["id"]) == (claim["value"], claim["delta"]) for claim in report["claims"])
        return {
            "report": report,
            "correct_claims": correct,
            "published_claims": len(report["claims"]),
            "required_claims": len(expected),
            "correct_lead": report["lead"] == case.expected_lead,
            "latency_ms": elapsed_ms,
        }

    return {
        "case": case.name,
        "expected_lead": case.expected_lead,
        "facts": facts,
        "template": evaluate(template, template_ms),
        "ai": {
            **evaluate(ai, ai_ms),
            "raw_lead": choice,
            "raw_correct_lead": choice == case.expected_lead,
            "fallback": fallback,
            "input_tokens": usage["prompt_eval_count"],
            "output_tokens": usage["eval_count"],
        },
    }


def aggregate(rows, variant, watts, price):
    samples = [row[variant] for row in rows]
    latencies = sorted(sample["latency_ms"] for sample in samples)
    elapsed = sum(latencies)
    return {
        "correct_claims": sum(sample["correct_claims"] for sample in samples),
        "published_claims": sum(sample["published_claims"] for sample in samples),
        "required_claims": sum(sample["required_claims"] for sample in samples),
        "correct_leads": sum(sample["correct_lead"] for sample in samples),
        "cases": len(samples),
        "p50_ms": median(latencies),
        "p95_ms": latencies[math.ceil(0.95 * len(latencies)) - 1],
        "total_inference_or_render_ms": elapsed,
        "api_fee_eur": 0.0,
        "estimated_energy_eur_per_report": elapsed / len(samples) * watts * price / 3_600_000_000,
    }


def run(output, model, watts, price):
    model_info = next((item for item in ollama_json("tags")["models"] if item["name"] == model), None)
    if model_info is None:
        raise ValueError(f"Modello locale assente. Esegui ollama pull {model}")
    cases = []
    for case in CASES:
        database = build_case(case, output)
        with connect(database, read_only=True) as db:
            facts = facts_from_week(weekly_report(db, FOCUS_WEEK, EVALUATION_DAY))
        cases.append((case, facts))

    # Warm-up excluded from the latency sample.
    model_lead(cases[0][1], model)
    rows = []
    for case, facts in cases:
        row = timed_reports(case, facts, model)
        rows.append(row)
        print(f"{case.name}: {row['ai']['raw_lead']} · {row['ai']['latency_ms']:.0f} ms", flush=True)

    ai_totals = aggregate(rows, "ai", watts, price)
    ai_totals.update({
        "raw_correct_leads": sum(row["ai"]["raw_correct_lead"] for row in rows),
        "fallbacks": sum(row["ai"]["fallback"] for row in rows),
        "total_input_tokens": sum(row["ai"]["input_tokens"] for row in rows),
        "total_output_tokens": sum(row["ai"]["output_tokens"] for row in rows),
    })
    result = {
        "environment": {
            "model": model, "model_digest": model_info["digest"], "ollama": ollama_json("version")["version"],
            "system": platform.system(), "architecture": platform.machine(), "python": platform.python_version(),
        },
        "method": {
            "repetitions_per_case": 1, "warmup_requests_excluded": 1,
            "latency_scope": "report generation from prepared facts through validation and formatting; end-to-end loopback for AI; excludes CSV import and metrics SQL",
            "energy_assumption_watts": watts, "energy_price_eur_per_kwh": price,
            "energy_scope": "estimate assumes constant power during measured report latency; excludes electricity measurement, warm-up, idle power, hardware and model download",
        },
        "template": aggregate(rows, "template", watts, price),
        "ai": ai_totals,
        "examples": rows,
    }
    (output / "benchmark.json").write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    write_showcase(output / "index.html", result)
    print(f"Risultati: {output / 'index.html'}")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path(".demo"))
    parser.add_argument("--model", default="qwen2.5:1.5b", help="Tag del modello già installato in Ollama")
    parser.add_argument("--watts", type=float, default=30, help="Potenza ipotizzata, non misurata")
    parser.add_argument("--eur-per-kwh", type=float, default=0.30)
    config = parser.parse_args()
    if not all(math.isfinite(value) and value >= 0 for value in (config.watts, config.eur_per_kwh)):
        parser.error("Potenza e prezzo devono essere numeri finiti e non negativi.")
    try:
        run(config.output, config.model, config.watts, config.eur_per_kwh)
    except (OSError, ValueError, KeyError) as error:
        parser.exit(1, f"Benchmark interrotto: {error}\n")


if __name__ == "__main__":
    main()
