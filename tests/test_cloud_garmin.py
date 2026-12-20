import json
import os
import csv
from datetime import date, datetime
from pathlib import Path

import pytest

from backend.cloud_garmin import sync_cloud
from backend.cloud_bootstrap_garmin import read_private_snapshot
from backend.cloud_web import CloudReadModel
from backend.cloud_whoop import decode_batch, encode_batch, parse_batch
from backend.import_whoop import FORMATS
from backend.snapshot_garmin import decode_rows, encode_rows
from backend.storage import connect
from backend.sync_garmin import decode_api_activity
from test_garmin_sync import Client


PAGES = json.loads((Path(__file__).parent / "fixtures/garmin_api_pages.json").read_text())


class Store:
    def __init__(self):
        self.version = 0
        self.cursor = date(2026, 12, 9)
        self.rows = [decode_api_activity(PAGES["2026-12-10:2026-12-12"][0][0])]
        self.fail_publish = False

    def read(self):
        return self.version, self.cursor, list(self.rows)

    def publish(self, *, expected_version, cursor, compressed, checksum):
        if self.fail_publish or expected_version != self.version:
            raise RuntimeError("concurrent write")
        self.rows = decode_rows(compressed)
        self.cursor = cursor
        self.version += 1


def test_cloud_batch_failure_and_rerun():
    store = Store()
    before = store.read()
    with pytest.raises(RuntimeError):
        sync_cloud(Client(fail_window="2026-12-13:2026-12-15"), store,
                   end=date(2026, 12, 15), overlap_days=0, window_days=3)
    assert store.read() == before
    result = sync_cloud(Client(), store, end=date(2026, 12, 15), overlap_days=0, window_days=3)
    assert result == {"windows": 2, "fetched": 4, "total": 4}
    assert store.cursor == date(2026, 12, 15)
    assert store.version == 1
    sync_cloud(Client(), store, end=date(2026, 12, 15), overlap_days=7)
    assert len(store.rows) == 4
    assert store.version == 2


def test_cloud_publish_conflict_preserves_visible_state():
    store = Store()
    before = store.read()
    store.fail_publish = True
    with pytest.raises(RuntimeError, match="concurrent"):
        sync_cloud(Client(), store, end=date(2026, 12, 12), overlap_days=0)
    assert store.read() == before


def test_bootstrap_snapshot_is_valid_and_private(tmp_path):
    row = decode_api_activity(PAGES["2026-12-10:2026-12-12"][0][0])
    compressed, _, _ = encode_rows([row])
    path = tmp_path / "snapshot.json.gz"
    path.write_bytes(compressed)
    os.chmod(path, 0o600)
    assert read_private_snapshot(path) == compressed
    os.chmod(path, 0o644)
    with pytest.raises(ValueError, match="not private"):
        read_private_snapshot(path)


def test_web_rebuilds_read_model_after_snapshot_change(tmp_path):
    first = decode_api_activity(PAGES["2026-12-10:2026-12-12"][0][0])
    second = decode_api_activity(PAGES["2026-12-10:2026-12-12"][0][1])
    active = {"id": "one", "rows": [first]}

    class Document:
        exists = True

        def __init__(self, value):
            self.value = value

        def to_dict(self):
            return self.value

    class Reference:
        def __init__(self, kind, identifier):
            self.kind = kind
            self.identifier = identifier

        def get(self):
            if self.kind == "wearables":
                return Document({"garmin_active": active["id"]})
            compressed, _, checksum = encode_rows(active["rows"])
            return Document({"compressed": compressed, "sha256": checksum})

    class Collection:
        def __init__(self, kind):
            self.kind = kind

        def document(self, identifier):
            return Reference(self.kind, identifier)

    class Client:
        def collection(self, kind):
            return Collection(kind)

    path = tmp_path / "private.duckdb"
    model = CloudReadModel(Client(), path)
    model.refresh()
    with connect(path, read_only=True) as db:
        assert db.execute("SELECT count(*) FROM garmin_activities").fetchone()[0] == 1
    active.update(id="two", rows=[first, second])
    model.refresh()
    with connect(path, read_only=True) as db:
        assert db.execute("SELECT count(*), count(DISTINCT activity_id) FROM garmin_activities").fetchone() == (2, 2)


def test_whoop_snapshot_roundtrip_into_dashboard_database(tmp_path):
    onset = datetime(2026, 12, 9, 23)
    wake = datetime(2026, 12, 10, 7)
    batch = {
        "cycles": [(wake, "UTC+01:00", None, onset, wake, 72.0, 55.0, 51.0)],
        "sleeps": [(wake, "UTC+01:00", onset, wake, 430.0, False)],
        "workouts": [(wake, "UTC+01:00", wake, datetime(2026, 12, 10, 8), "Weightlifting", 60.0, 8.0)],
    }
    compressed, checksum = encode_batch(batch)
    assert decode_batch(compressed) == batch
    from backend.cloud_web import build_database

    path = tmp_path / "dashboard.duckdb"
    row = decode_api_activity(PAGES["2026-12-10:2026-12-12"][0][0])
    build_database(path, [row], decode_batch(compressed))
    with connect(path, read_only=True) as db:
        assert db.execute("SELECT count(*) FROM garmin_activities").fetchone()[0] == 1
        assert db.execute("SELECT count(*) FROM whoop_sleeps").fetchone()[0] == 1
        assert db.execute("SELECT recovery, hrv FROM whoop_cycles").fetchone() == (72.0, 55.0)


def test_complete_whoop_csv_batch_is_required(tmp_path):
    values = {
        "Cycle start time": "2026-12-10T07:00:00",
        "Cycle timezone": "UTC+01:00",
        "Sleep onset": "2026-12-09T23:00:00",
        "Wake onset": "2026-12-10T07:00:00",
        "Nap": "false",
        "Workout start time": "2026-12-10T07:00:00",
        "Workout end time": "2026-12-10T08:00:00",
        "Activity name": "Weightlifting",
        "Duration (min)": "60",
    }
    for kind, (filename, _, columns) in FORMATS.items():
        names = [name for name, _, _ in columns]
        with (tmp_path / filename).open("w", newline="") as output:
            writer = csv.DictWriter(output, fieldnames=names)
            writer.writeheader()
            writer.writerow({name: values.get(name, "") for name in names})
    batch = parse_batch(tmp_path)
    assert {kind: len(rows) for kind, rows in batch.items()} == {"cycles": 1, "sleeps": 1, "workouts": 1}
    assert decode_batch(encode_batch(batch)[0]) == batch
    (tmp_path / "sleeps.csv").write_text("Cycle start time,Cycle timezone,Sleep onset,Wake onset,Asleep duration (min),Nap\n")
    with pytest.raises(ValueError, match="no cycles or sleeps"):
        parse_batch(tmp_path)
