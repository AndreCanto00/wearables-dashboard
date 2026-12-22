import json
from statistics import median

import pytest

from assistant import agent, dataset, evaluate, gemini
from assistant.agent import Turn, ask
from assistant.rules import Rules
from assistant.tools import DECLARATIONS, MetricTools
from backend.storage import connect


class Script:
    """A model that replays fixed turns."""

    def __init__(self, *turns):
        self.turns = list(turns)

    def next_calls(self, question, today, history):
        return Turn(self.turns.pop(0) if len(self.turns) > 1 else self.turns[0], {"input_tokens": 10})


@pytest.fixture(scope="module")
def database(tmp_path_factory):
    return dataset.build_database(tmp_path_factory.mktemp("assistant"))


@pytest.fixture(scope="module")
def tools(database):
    with connect(database[0], read_only=True) as connection:
        yield MetricTools(connection, dataset.TODAY)


@pytest.fixture(scope="module")
def items(database):
    return dataset.questions(database[1])


WEEK = ("weekly_metric", {"metric": "hrv", "day": "2026-12-16"})


def answer(status="answered", text="Done.", values=()):
    return [("answer", {"status": status, "text": text, "values": list(values)})]


def test_question_set_is_large_unique_and_mixed(items):
    assert len(items) >= 150 and len({item["question"] for item in items}) == len(items)
    refusals = [item for item in items if item["status"] != "answered"]
    assert len(refusals) >= 40 and len([item for item in items if item["category"] == "free wording"]) >= 20
    assert all((item["value"] is not None) == (item["status"] == "answered") for item in items)


def test_functions_reproduce_every_expected_value(items, tools):
    """The expected values never pass through the database or the metric code."""
    for item in items:
        if item["tool"] is None:
            continue
        arguments = dict(item["arguments"])
        if "week" in arguments:
            arguments["day"] = arguments.pop("week")
        found = agent.numbers(tools.call(item["tool"], arguments))
        if item["status"] == "answered":
            assert any(abs(abs(item["value"]) - value) <= evaluate.TOLERANCE for value in found), item


@pytest.mark.parametrize("name, arguments", [
    ("drop_table", {}), ("weekly_metric", {}), ("weekly_metric", {"metric": ["hrv"], "day": "2026-12-16"}),
    ("weekly_metric", {"metric": "hrv; DROP TABLE x", "day": "2026-12-16"}), ("night", {"wake_day": "9999-12-31"}),
    ("night", {"wake_day": None}), ("metric_trend", {"metric": "hrv", "weeks": 5000}),
    ("metric_trend", {"metric": "hrv", "weeks": True}), ("night", "2026-12-16"),
    ("activities", {"kind": "run", "first_day": "2026-12-10", "last_day": "2026-12-01"}),
    ("period_summary", {"metric": "hrv", "first_day": "2026-12-01"}),
    ("period_summary", {"metric": "hrv", "first_day": "2026-12-01", "last_day": "2026-12-05", "threshold": "5"}),
    ("period_summary", {"metric": "hrv", "first_day": "2026-12-01", "last_day": "2026-12-05", "sql": "x"}),
    ("hrv_forecast", {"sql": "SELECT 1"}),
])
def test_invalid_calls_return_an_error(tools, name, arguments):
    assert set(tools.call(name, arguments)) == {"error"}


def test_recorded_number_is_accepted(tools):
    value = tools.call(*WEEK)["value"]
    result = ask("HRV last week?", Script([WEEK], answer(text=f"Your HRV was {value} ms.", values=[value])), tools)
    assert (result.status, result.values, result.problem) == ("answered", [value], None)


@pytest.mark.parametrize("final, problem", [
    (answer(text="It was 999.", values=[999]), "number_not_in_results"),
    (answer(status="no_data", text="Probably 999 ms."), "number_not_in_results"),
    (answer(text="Fine."), "invalid_answer"),
    (answer(status="unsupported", values=[1]), "invalid_answer"),
    ([("answer", None)], "invalid_answer"),
    ([WEEK, *answer()], "answer_before_results"),
    ([], "no_function_call"),
])
def test_unverified_answers_are_never_shown(tools, final, problem):
    result = ask("HRV last week?", Script([WEEK], final), tools)
    assert (result.status, result.text, result.values, result.problem) == (
        "unverified", agent.SAFE_TEXT, [], problem)


def test_blocked_answer_can_be_repaired_once(tools):
    value = tools.call(*WEEK)["value"]
    wrong, good = answer(text="It was 999.", values=[999]), answer(text=f"It was {value} ms.", values=[value])
    assert ask("HRV?", Script([WEEK], wrong, good), tools).status == "answered"
    assert ask("HRV?", Script([WEEK], wrong, wrong, good), tools).problem == "number_not_in_results"


def test_median_may_not_be_called_an_average(tools):
    value = tools.call(*WEEK)["value"]
    for text in (f"Your average was {value} ms.", f"In media {value} ms."):
        assert ask("HRV?", Script([WEEK], answer(text=text, values=[value])), tools).problem == "median_called_average"


def test_requested_dates_may_be_repeated_but_not_used_as_values(tools):
    call = ("activities", {"kind": "gym", "first_day": "2026-12-07", "last_day": "2026-12-20"})
    text = "Dal 7 al 20 dicembre 2026: 4 volte."
    assert ask("Palestra?", Script([call], answer(text=text, values=[4])), tools).status == "answered"
    assert ask("Palestra?", Script([call], answer(text=text, values=[20])), tools).problem == "number_not_in_results"


def test_number_without_a_function_call_is_rejected(tools):
    assert ask("HRV?", Script(answer(text="It was 60.", values=[60])), tools).problem == "number_not_in_results"


def test_limits_stop_long_loops_and_questions(tools):
    assert ask("HRV?", Script([WEEK]), tools).problem == "too_many_turns"
    assert ask("HRV?", Script([WEEK] * 7), tools).problem == "too_many_calls"
    unused = Script(answer())
    assert ask("x" * 301, unused, tools).usage["turns"] == 0


def test_tools_do_not_change_the_database(database):
    with connect(database[0], read_only=True) as connection:
        before = connection.execute("SELECT count(*), sum(hrv) FROM whoop_cycles").fetchone()
        for item in DECLARATIONS:
            MetricTools(connection, dataset.TODAY).call(item["name"], {})
        assert connection.execute("SELECT count(*), sum(hrv) FROM whoop_cycles").fetchone() == before


def test_wrong_number_counts_as_the_harmful_outcome(items):
    item = next(item for item in items if item["category"] == "unsupported")
    row = evaluate.score(item, agent.Result("answered", "5", [5], [], {}))
    assert row["wrong_number"] and not row["correct"]


def test_rules_answer_the_template_questions(items, database):
    chosen = [item for item in items if item["category"] in ("weekly value", "trend", "night")]
    assert evaluate.evaluate(Rules(), chosen, database[0])[0]["correct"] == 1


def test_gemini_request_returns_model_parts_unchanged(tools):
    content = {"role": "model", "parts": [
        {"thoughtSignature": "abc", "functionCall": {"id": "1", "name": WEEK[0], "args": WEEK[1]}}]}
    turn = gemini.parse({"candidates": [{"content": content}], "usageMetadata": {
        "promptTokenCount": 100, "candidatesTokenCount": 20, "thoughtsTokenCount": 5}})
    assert turn.calls == [WEEK] and turn.usage == {"input_tokens": 100, "output_tokens": 25}
    body = gemini.request_body("HRV?", dataset.TODAY, [(turn, [tools.call(*WEEK)])], "LOW")
    json.dumps(body)
    assert body["contents"][1] == content
    assert body["contents"][2]["parts"][0]["functionResponse"]["id"] == "1"
    assert body["toolConfig"]["functionCallingConfig"]["mode"] == "ANY"
    assert "allowedFunctionNames" not in body["toolConfig"]["functionCallingConfig"]
    last = gemini.request_body("HRV?", dataset.TODAY, [(turn, [{}])] * (agent.MAX_TURNS - 1), "LOW")
    assert last["toolConfig"]["functionCallingConfig"]["allowedFunctionNames"] == ["answer"]
    assert "Tuesday" in body["systemInstruction"]["parts"][0]["text"]
    assert gemini.parse({}).calls == []


def test_trend_compares_the_recent_half_with_the_earlier_half(tools):
    records = dataset.Records()
    weeks = [records.week("run_km", dataset.LAST_WEEK - 7 * number * dataset.DAY) for number in range(8)]
    result = tools.call("metric_trend", {"metric": "run_km", "weeks": 8})
    assert result["change"] == pytest.approx(median(weeks[:4]) - median(weeks[4:]), abs=0.11)
    assert result["change"] < 0 and result["meaning"] == "total for the week"
    assert tools.call("metric_trend", {"metric": "sleep_minutes", "weeks": 3})["meaning"] == "median minutes per night"


@pytest.mark.parametrize("metric", list(dataset.NAMES))
def test_period_summary_matches_the_source_records(tools, metric):
    records, first, last = dataset.Records(), dataset.date(2026, 12, 1), dataset.TODAY
    if metric in ("run_km", "gym_minutes"):
        days = dict(records.between(records.runs if metric == "run_km" else records.gym, first, last))
    else:
        days = {day: night[metric] for day, night in records.nights.items() if first <= day <= last}
    limit = median(days.values())
    result = tools.call("period_summary", {
        "metric": metric, "first_day": str(first), "last_day": str(last), "threshold": limit})
    assert result["days"] == len(days) and result["typical"] == pytest.approx(limit, abs=0.11)
    assert result["days_below"] == sum(value < limit for value in days.values())
    for name, pick in (("highest", max), ("lowest", min)):
        wanted = pick(days.values())
        assert result[name]["days"] == [str(day) for day in sorted(days) if days[day] == wanted]
        assert result[name]["value"] == pytest.approx(wanted, abs=0.11)
    if metric in ("run_km", "gym_minutes"):
        assert result["total"] == pytest.approx(sum(days.values()), abs=0.11)


def test_long_and_missing_periods(tools):
    everything = tools.call("period_summary", {"metric": "run_km", "first_day": "2000-01-01", "last_day": "2100-01-01"})
    assert everything["highest"]["value"] == round(max(km for _, km in dataset.Records().runs), 1)
    assert everything["last_day"] == str(dataset.TODAY)
    for name, extra in (("period_summary", {"metric": "hrv"}), ("activities", {"kind": "run"})):
        assert "reason" in tools.call(name, {**extra, "first_day": "2026-03-01", "last_day": "2026-03-31"})


def test_week_in_progress_is_not_compared_with_a_full_week(tools):
    week = tools.call("weekly_metric", {"metric": "run_km", "day": str(dataset.TODAY)})
    assert "usual" not in week and week["difference"] is None and "not over" in week["note"]
    assert "note" not in tools.call("weekly_metric", {"metric": "run_km", "day": "2026-12-20"})


def test_model_failure_gives_the_safe_message(tools):
    class Broken:
        def next_calls(self, *_):
            raise agent.ModelError("HTTP 500")

    assert ask("HRV?", Broken(), tools).problem == "model_unavailable"


def test_instructions_name_last_week():
    assert '"Last week" is 2026-12-14 to 2026-12-20' in agent.instructions(dataset.TODAY)


def test_evaluation_stops_at_the_cost_limit(items, database):
    with pytest.raises(SystemExit, match="cost limit"):
        evaluate.evaluate(Script(answer("unsupported", "No.")), items, database[0], max_cost=0)
