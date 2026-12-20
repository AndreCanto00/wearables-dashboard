"""Report selection and shared deterministic rendering."""

import json
from urllib.request import Request, urlopen

METRICS = (
    ("gym", "gym_minutes", "Palestra", "min"),
    ("sleep", "sleep_minutes", "Sonno mediano", "min"),
    ("recovery", "recovery", "Recupero mediano", "%"),
)
LEADS = ("gym", "sleep", "recovery", "coverage", "stable")
MATERIAL_THRESHOLDS = {"gym": 30, "sleep": 20, "recovery": 8}
SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "properties": {"lead": {"type": "string", "enum": list(LEADS)}},
    "required": ["lead"],
}
PROMPT = """Choose one headline ID. Return JSON only: {"lead":"ID"}.
When limited is true, return coverage.
When limited is false, coverage is invalid. The scores are already normalized and nonnegative.
Return the key with the highest score. If all scores are below 1, return stable.
Example: {"limited":false,"scores":{"gym":0.2,"sleep":1.8,"recovery":1.1}} => {"lead":"sleep"}
Example: {"limited":false,"scores":{"gym":0.4,"sleep":0.2,"recovery":0.5}} => {"lead":"stable"}
Example: {"limited":true,"scores":{"gym":2.1}} => {"lead":"coverage"}"""


def facts_from_week(week):
    return {
        "complete": week["complete"],
        "metrics": {key: week["metrics"][metric] for key, metric, *_ in METRICS},
    }


def coverage_required(facts):
    return not facts["complete"] or any(
        facts["metrics"][key]["delta"] is None for key in ("sleep", "recovery")
    )


def template_lead(facts):
    return "coverage" if coverage_required(facts) else "gym"


def render_report(facts, lead):
    claims = []
    for key, _, label, unit in METRICS:
        metric = facts["metrics"][key]
        value, delta = metric["value"], metric["delta"]
        if value is None:
            continue
        description = f"{label} {value:g}{unit if unit == '%' else ' ' + unit}"
        if delta is not None:
            delta_unit = " punti" if key == "recovery" else " min"
            description += f" ({delta:+g}{delta_unit} rispetto allo storico)"
        if key == "sleep":
            description += f", su {metric['samples']} notti"
        claims.append({"id": key, "value": value, "delta": delta, "text": description + "."})

    headings = {
        "coverage": "Copertura limitata per il confronto",
        "stable": "Indicatori nella fascia abituale",
        "gym": "In evidenza: palestra",
        "sleep": "In evidenza: sonno",
        "recovery": "In evidenza: recupero",
    }
    claims.sort(key=lambda claim: claim["id"] != lead)
    return {"lead": lead, "heading": headings[lead], "claims": claims}


def valid_lead(facts, lead):
    if coverage_required(facts):
        return lead == "coverage"
    if lead == "coverage":
        return False
    if lead == "stable":
        return all(
            facts["metrics"][key]["delta"] is not None and abs(facts["metrics"][key]["delta"]) < threshold
            for key, threshold in MATERIAL_THRESHOLDS.items()
        )
    return lead in facts["metrics"] and facts["metrics"][lead]["delta"] is not None


def ollama_json(path, payload=None):
    data = json.dumps(payload).encode() if payload is not None else None
    request = Request(f"http://127.0.0.1:11434/api/{path}", data=data, headers={"Content-Type": "application/json"})
    with urlopen(request, timeout=60) as response:
        return json.load(response)


def model_lead(facts, model):
    # The caller builds these facts from generated synthetic CSVs only.
    scores = {
        key: abs(facts["metrics"][key]["delta"]) / threshold
        for key, threshold in MATERIAL_THRESHOLDS.items()
        if facts["metrics"][key]["delta"] is not None
    }
    context = {"limited": coverage_required(facts), "scores": scores}
    response = ollama_json("chat", {
        "model": model,
        "messages": [
            {"role": "system", "content": PROMPT},
            {"role": "user", "content": json.dumps(context, separators=(",", ":"), sort_keys=True)},
        ],
        "format": SCHEMA,
        "stream": False,
        "keep_alive": "10m",
        "options": {"temperature": 0, "seed": 42, "num_predict": 64},
    })
    content = response["message"]["content"]
    try:
        choice = json.loads(content)
    except json.JSONDecodeError:
        choice = None
    lead = choice["lead"] if isinstance(choice, dict) and set(choice) == {"lead"} and choice["lead"] in LEADS else None
    return lead, response
