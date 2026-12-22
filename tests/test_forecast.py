"""Serving must match training, fall back safely and never see personal data."""

import json
import random
from datetime import date, datetime, timedelta

import pytest

from backend import api
from backend.forecast import FEATURES, MODEL_PATH, ModelError, apply_model, checksum, features, forecast, load_model
from backend.forecast_job import MARKER, run
from backend.forecast_store import (
    HISTORY_DAYS,
    REPLAY_DAYS,
    SCORED_WINDOW,
    current,
    hrv_history,
    issue,
    monitor,
    replay,
    scored,
)
from backend.storage import connect, initialize

DAY = timedelta(days=1)
START = date(2026, 1, 1)


def nights(count=40, level=60, seed=3, spread=5):
    generator = random.Random(seed)
    return {START + index * DAY: level + generator.gauss(0, spread) for index in range(count)}


def add_nights(connection, history):
    for day, value in history.items():
        wake = datetime(day.year, day.month, day.day, 7)
        connection.execute("INSERT INTO whoop_cycles VALUES (?, 'UTC+01:00', NULL, ?, ?, 60, ?, 50)",
                           [wake, wake - timedelta(hours=8), wake, value])


@pytest.fixture
def db(tmp_path):
    with connect(tmp_path / "forecast.duckdb") as connection:
        initialize(connection)
        yield connection


def changed_model(tmp_path, *, resign=True, **changes):
    document = json.loads(MODEL_PATH.read_text())
    document["model"].update(changes)
    if resign:
        document["sha256"] = checksum(document["model"])
    path = tmp_path / "model.json"
    path.write_text(json.dumps(document))
    return path


def test_serving_features_match_the_training_code():
    pd = pytest.importorskip("pandas")
    from ml.features import person_features

    history = nights(60)
    for index in (4, 5, 11, 20, 21, 22, 23, 24, 25, 26, 27, 28, 40):
        del history[START + index * DAY]
    days = pd.date_range(START, periods=60)
    person = pd.DataFrame({"id": "p", "date": days, "hrv": [history.get(day.date()) for day in days]})
    for column in ("sleeping_hr", "resting_hr", "sleep_minutes", "sleep_efficiency", "steps", "very_active"):
        person[column] = float("nan")
    expected = person_features(person)
    for position, day in enumerate(days):
        serving = features(history, day.date())
        for name in FEATURES:
            value = expected.loc[position, name]
            if pd.isna(value):
                assert serving[name] is None or (name == "hrv_nights7" and serving[name] == 0), (day, name)
            else:
                assert serving[name] == pytest.approx(value), (day, name)


def test_exported_coefficients_reproduce_scikit_learn(tmp_path):
    pytest.importorskip("sklearn")
    from test_hrv_model import raw_days

    from ml.dataset import clean
    from ml.evaluate import HrvModel
    from ml.export import content, write
    from ml.features import build

    rows = build(clean(raw_days(people=8, days=40)))
    results = {"data": {"source": "synthetic"}, "follow_up_hrv_history_only": {}}
    path = tmp_path / "exported.json"
    write(content(rows, results), path)
    served = load_model(path)
    expected = HrvModel("ridge").fit(rows[["id", "date", "target", *FEATURES]]).predict(rows)
    for position in range(0, len(rows), 25):
        inputs = {name: float(rows.loc[position, name]) for name in FEATURES}
        assert apply_model(served, inputs) == pytest.approx(expected[position], abs=1e-6)


def test_forecast_ignores_the_target_night_and_later():
    history = nights()
    target = START + 20 * DAY
    before = forecast({day: value for day, value in history.items() if day < target}, target, load_model)
    assert before["method"] == "model" and before["low"] < before["value"] < before["high"]
    assert forecast(history, target, load_model) == before


@pytest.mark.parametrize("change", [
    {"resign": False, "intercept": 50.0},
    {"schema_version": 2},
    {"coefficient": [1.0]},
    {"scale": [0.0] * len(FEATURES)},
    {"half_width": -1},
])
def test_a_damaged_model_falls_back_to_the_mean(tmp_path, change):
    path = changed_model(tmp_path, **change)
    with pytest.raises(ModelError):
        load_model(path)
    target = START + 20 * DAY
    result = forecast(nights(), target, lambda: load_model(path))
    assert (result["method"], result["reason"]) == ("baseline", "invalid_model")
    assert result["value"] == pytest.approx(sum(nights()[target - i * DAY] for i in range(1, 8)) / 7)
    assert result["low"] is None


def test_missing_model_file_and_unusual_input_fall_back(tmp_path):
    target = START + 20 * DAY
    assert forecast(nights(), target, lambda: load_model(tmp_path / "none.json"))["reason"] == "invalid_model"
    assert forecast(nights(level=180), target, load_model)["reason"] == "outside_training_range"
    negative = changed_model(tmp_path, intercept=-500.0)
    assert forecast(nights(), target, lambda: load_model(negative))["reason"] == "invalid_prediction"


def test_too_few_nights_give_no_value():
    result = forecast(nights(2), START + 2 * DAY, load_model)
    assert (result["method"], result["reason"], result["value"]) == ("none", "not_enough_nights", None)


def test_issued_forecast_is_never_rewritten(db):
    history = nights(20)
    add_nights(db, history)
    target = START + 20 * DAY
    first = issue(db, target, load_model)
    db.execute("UPDATE whoop_cycles SET hrv = hrv + 20")
    assert issue(db, target, load_model) is None
    assert db.execute("SELECT value FROM hrv_forecasts").fetchall() == [(pytest.approx(first["value"]),)]


def test_a_model_that_does_worse_is_paused_and_can_recover(db, tmp_path):
    add_nights(db, nights(60))
    biased = changed_model(tmp_path, intercept=25.0)
    methods = []
    for index in range(10, 30):
        methods.append(issue(db, START + index * DAY, lambda: load_model(biased)))
    assert [row["method"] for row in methods[:14]] == ["model"] * 14
    assert {(row["method"], row["reason"]) for row in methods[14:]} == {("baseline", "recent_error")}
    assert all(row["model_value"] for row in methods)
    assert "recent_error" in monitor(db, START + 30 * DAY)["warnings"]
    for index in range(30, 60):
        last = issue(db, START + index * DAY, load_model)
    assert last["method"] == "model"


def test_monitoring_reports_missing_nights_and_level_shift(db):
    history = nights(40)
    add_nights(db, {day: value + (20 if day >= START + 26 * DAY else 0) for day, value in history.items()})
    assert monitor(db, START + 40 * DAY)["warnings"] == ["level_shift"]
    db.execute("DELETE FROM whoop_cycles WHERE wake_onset::DATE >= ?", [START + 28 * DAY])
    assert "missing_nights" in monitor(db, START + 40 * DAY)["warnings"]


def test_history_pairs_each_night_with_its_forecast_and_keeps_gaps(db):
    history = nights(40)
    del history[START + 35 * DAY]
    add_nights(db, history)
    issued = {START + index * DAY: issue(db, START + index * DAY, load_model) for index in range(30, 41)}
    rows = {row["date"]: row for row in current(db)["history"]}
    assert list(rows) == [START + index * DAY for index in range(40 - HISTORY_DAYS, 40)]
    assert rows[START + 35 * DAY]["actual"] is None
    assert rows[START + 35 * DAY]["value"] == pytest.approx(issued[START + 35 * DAY]["value"])
    assert rows[START + 36 * DAY]["actual"] == pytest.approx(history[START + 36 * DAY])
    assert rows[START + 20 * DAY]["value"] is None
    assert (rows[START + 36 * DAY]["method"], rows[START + 36 * DAY]["reason"]) == ("model", None)


def test_history_says_why_a_night_has_no_range(db):
    history = nights(40)
    history[START + 35 * DAY] = 10 * load_model()["hrv_range"][1]
    add_nights(db, history)
    replay(db, load_model)
    row = {row["date"]: row for row in current(db)["history"]}[START + 36 * DAY]
    assert (row["method"], row["reason"], row["low"]) == ("baseline", "outside_training_range", None)
    assert row["value"] is not None


def test_steady_data_raises_no_warning(db):
    add_nights(db, nights(60))
    for index in range(10, 60):
        issue(db, START + index * DAY, load_model)
    assert monitor(db, START + 60 * DAY)["warnings"] == []


def test_job_refuses_a_database_without_the_synthetic_marker(tmp_path):
    path = tmp_path / "personal.duckdb"
    with connect(path) as connection:
        initialize(connection)
        add_nights(connection, nights(20))
    with pytest.raises(ValueError, match="not marked as synthetic"):
        run(path)
    with connect(path, read_only=True) as connection:
        assert not connection.execute(
            "SELECT count(*) FROM information_schema.tables WHERE table_name = 'hrv_forecasts'").fetchone()[0]
    (tmp_path / MARKER).touch()
    assert run(path)["method"] == "model"
    assert run(path)["status"] == "already_issued"


def test_a_database_without_forecasts_shows_only_the_mean(db, monkeypatch):
    add_nights(db, nights(20))
    monkeypatch.setattr("backend.forecast.load_model", lambda *_: pytest.fail("model loaded"))
    result = current(db)
    assert (result["method"], result["reason"], result["model_version"]) == ("baseline", None, None)
    assert result["target_date"] == START + 20 * DAY
    assert len(result["history"]) == HISTORY_DAYS
    assert all(row["value"] is None for row in result["history"])


def test_forecast_route_handles_empty_and_missing_databases(tmp_path, monkeypatch):
    path = tmp_path / "empty.duckdb"
    monkeypatch.setenv("WEARABLES_DATABASE", str(path))
    assert api.get_forecast() is None
    with connect(path) as connection:
        initialize(connection)
    assert api.get_forecast() is None


def test_replay_matches_forecasts_issued_night_by_night(db):
    history = nights(120)
    del history[START + 80 * DAY]
    add_nights(db, history)
    replay(db, load_model)
    columns = "target_date, reason, model_value, baseline, nights, model_version"
    replayed = db.execute(f"SELECT {columns} FROM hrv_forecasts ORDER BY target_date").fetchall()
    db.execute("DROP TABLE hrv_forecasts")
    for index in range(120 - REPLAY_DAYS, 121):
        issue(db, START + index * DAY, load_model)
    assert replayed == db.execute(f"SELECT {columns} FROM hrv_forecasts ORDER BY target_date").fetchall()
    assert len(replayed) == REPLAY_DAYS + 1
    assert current(db)["method"] == "model"
    assert current(db)["monitoring"]["errors"]["nights"] == SCORED_WINDOW


@pytest.mark.parametrize("spread", [4, 15])
def test_the_range_adapts_to_how_variable_a_person_is(db, spread):
    add_nights(db, nights(400, level=60, spread=spread))
    history = hrv_history(db)
    fixed, inside, widths = load_model()["half_width"], [], []
    for last in range(120, 400, 28):
        db.execute("DROP TABLE IF EXISTS hrv_forecasts")
        db.execute("DELETE FROM whoop_cycles")
        add_nights(db, {day: value for day, value in history.items() if day < START + last * DAY})
        replay(db, load_model)
        for row in scored(db, START + last * DAY):
            inside.append(abs(row["model_value"] - row["actual"]) <= row["model_half_width"])
            widths.append(row["model_half_width"])
    assert 0.72 <= sum(inside) / len(inside) <= 0.88
    assert (min(widths) > fixed) if spread == 15 else (max(widths) < fixed)


def test_the_range_never_uses_the_night_it_covers(db):
    history = nights(100)
    add_nights(db, history)
    replay(db, load_model)
    night = START + 99 * DAY
    before = db.execute("SELECT model_half_width FROM hrv_forecasts WHERE target_date = ?", [night]).fetchone()
    db.execute("DROP TABLE hrv_forecasts")
    db.execute("UPDATE whoop_cycles SET hrv = hrv + 60 WHERE wake_onset::DATE = ?", [night])
    replay(db, load_model)
    assert db.execute("SELECT model_half_width FROM hrv_forecasts WHERE target_date = ?", [night]).fetchone() == before


def test_too_few_errors_keep_the_width_of_the_model(db):
    add_nights(db, nights(20))
    replay(db, load_model)
    result = current(db)
    assert result["high"] - result["value"] == pytest.approx(load_model()["half_width"])


def test_replay_pauses_a_bad_model_and_accepts_an_empty_database(db, tmp_path):
    replay(db, load_model)
    assert current(db) is None
    add_nights(db, nights(100))
    replay(db, lambda: load_model(changed_model(tmp_path, intercept=25.0)))
    assert (current(db)["method"], current(db)["reason"]) == ("baseline", "recent_error")


def test_a_failed_forecast_does_not_stop_the_private_dashboard(tmp_path, monkeypatch, capsys):
    from backend import cloud_web
    monkeypatch.setattr(cloud_web, "replay", lambda *_: 1 / 0)
    cloud_web.add_forecasts(tmp_path / "private.duckdb")
    assert "forecast_failed" in capsys.readouterr().out


def test_private_web_image_contains_the_model_but_not_the_demo_job():
    from infra.gcp.build_web import WEB_MODULES
    assert {"forecast.py", "forecast_store.py", "models/hrv_ridge.json"} <= WEB_MODULES
    assert not any("job" in name for name in WEB_MODULES)
