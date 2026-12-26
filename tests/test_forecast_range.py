"""The served range must match the published experiment and never look ahead."""

import json
import random
from datetime import date, timedelta

import pytest
from test_forecast import add_nights, nights

from backend.forecast import ModelError, checksum, load_model
from backend.forecast_job import MARKER, run
from backend.forecast_range import RANGE_PATH, load_range, width_ratio
from backend.forecast_store import issue
from backend.storage import connect, initialize

START, DAY = date(2026, 1, 1), timedelta(days=1)


@pytest.fixture
def db(tmp_path):
    with connect(tmp_path / "range.duckdb") as connection:
        initialize(connection)
        yield connection


def issue_all(db, first, last):
    return [issue(db, START + index * DAY, load_model, load_range=load_range) for index in range(first, last)]


def test_served_range_matches_the_experiment():
    np = pytest.importorskip("numpy")
    pytest.importorskip("sklearn")
    from ml.dataset import DAILY_SHA256
    from ml.ranges import OUTPUT, OWN_WINDOW, blended

    content, published = load_range(), json.loads(OUTPUT.read_text())
    assert published["selected"] == "scaled and personal"
    assert content["training"]["sha256"] == published["data_sha256"] == DAILY_SHA256
    assert content["training"]["people"] == published["people"]
    assert content["prior_nights"] in published["prior_nights_by_fold"] and content["own_nights"] == OWN_WINDOW
    generator = random.Random(5)
    for count in (0, 1, 7, 30, 56, 80):
        own = [abs(generator.gauss(0, 0.2)) for _ in range(count)]
        expected = blended(np.array(content["others"]), np.array(own[-OWN_WINDOW:]), content["prior_nights"])
        # Rounding at exactly 80% may pick either of two neighbouring errors.
        assert width_ratio(content, own) == pytest.approx(expected, abs=0.01)


@pytest.mark.parametrize("change", [{"others": []}, {"others": [0.3, 0.1]}, {"prior_nights": 0}, {"schema_version": 2}])
def test_a_damaged_range_keeps_the_fixed_width(tmp_path, db, change):
    content = {**load_range(), **change}
    path = tmp_path / "range.json"
    path.write_text(json.dumps({"sha256": checksum(content), "range": content}))
    with pytest.raises(ModelError):
        load_range(path)
    add_nights(db, nights(20))
    result = issue(db, START + 20 * DAY, load_model, load_range=lambda: load_range(path))
    assert result["model_half_width"] == load_model()["half_width"] and result["range_nights"] is None


def test_the_job_warns_when_the_range_file_changed(tmp_path):
    (tmp_path / MARKER).touch()
    with connect(tmp_path / "demo.duckdb") as connection:
        initialize(connection)
        add_nights(connection, nights(20))
    document = json.loads(RANGE_PATH.read_text())
    document["range"]["prior_nights"] = 3
    path = tmp_path / "changed.json"
    path.write_text(json.dumps(document))
    result = run(tmp_path / "demo.duckdb", range_path=path)
    assert result["method"] == "model" and "fixed_range" in result["warnings"]


def test_a_new_person_starts_with_others_and_then_uses_own_nights(db):
    add_nights(db, nights(80, spread=4))
    first, *_, last = issue_all(db, 10, 80)
    assert first["range_nights"] == 0
    assert first["model_half_width"] == pytest.approx(width_ratio(load_range(), []) * first["baseline"])
    assert last["range_nights"] == load_range()["own_nights"]
    assert last["model_half_width"] < first["model_half_width"]


@pytest.mark.parametrize("spread", [4, 15])
def test_the_range_holds_about_80_percent_for_steady_and_variable_people(db, spread):
    history = nights(300, spread=spread)
    add_nights(db, history)
    rows = [row for row in issue_all(db, 10, 300) if row["model_value"] is not None][30:]
    inside = [abs(row["model_value"] - history[row["target_date"]]) <= row["model_half_width"] for row in rows]
    assert 0.72 <= sum(inside) / len(inside) <= 0.88


def test_the_range_never_uses_the_night_it_covers(db):
    add_nights(db, nights(60))
    issue_all(db, 10, 59)
    db.execute("UPDATE whoop_cycles SET hrv = hrv + 60 WHERE wake_onset::DATE = ?", [START + 59 * DAY])
    changed = issue(db, START + 59 * DAY, load_model, load_range=load_range)
    db.execute("UPDATE whoop_cycles SET hrv = hrv - 60 WHERE wake_onset::DATE = ?", [START + 59 * DAY])
    db.execute("DELETE FROM hrv_forecasts WHERE target_date = ?", [START + 59 * DAY])
    assert issue(db, START + 59 * DAY, load_model, load_range=load_range) == changed
