from backend.cloud_web import build_database
from backend.storage import connect
from backend.whoop_api_window import empty_state


def test_api_tables_can_be_staged_without_changing_csv_read_model(tmp_path):
    api = empty_state()
    api["records"]["workouts"]["synthetic-api"] = {
        "api_id": "synthetic-api", "cycle_api_id": None,
        "start_utc": "2026-07-10T16:00:00+00:00", "end_utc": "2026-07-10T17:00:00+00:00",
        "api_offset": "+01:00", "start_local_api": "2026-07-10T17:00:00",
        "end_local_api": "2026-07-10T18:00:00", "activity": "Weightlifting",
        "duration_minutes": 60.0, "strain": 10.0,
    }
    csv_batch = {
        "cycles": [], "sleeps": [],
        "workouts": [("2026-07-10T08:00:00", "UTC+02:00", "2026-07-10T16:00:00",
                      "2026-07-10T17:00:00", "Weightlifting", 60.0, 10.0)],
    }
    path = tmp_path / "staged.duckdb"
    build_database(path, [], csv_batch, api)
    with connect(path, read_only=True) as db:
        assert db.execute("select count(*) from whoop_workouts").fetchone()[0] == 1
        assert db.execute("select count(*) from whoop_api_workouts").fetchone()[0] == 1


def test_api_cutover_keeps_csv_wall_times_but_uses_api_values(tmp_path):
    api = empty_state()
    api["records"]["cycles"]["cycle"] = {
        "api_id": "cycle", "start_utc": "2026-07-01T06:00:00+00:00",
        "end_utc": "2026-07-02T07:00:00+00:00", "api_offset": "+01:00",
        "start_local_api": "2026-07-01T07:00:00", "end_local_api": "2026-07-02T08:00:00",
    }
    api["records"]["sleeps"]["sleep"] = {
        "api_id": "sleep", "cycle_api_id": "cycle",
        "start_utc": "2026-07-01T20:00:00+00:00", "end_utc": "2026-07-02T05:00:00+00:00",
        "api_offset": "+01:00", "start_local_api": "2026-07-01T21:00:00",
        "end_local_api": "2026-07-02T06:00:00", "nap": False, "asleep_minutes": 475.5,
    }
    api["records"]["recovery"]["cycle"] = {
        "api_id": "cycle", "cycle_api_id": "cycle", "sleep_api_id": "sleep",
        "recovery": 78.0, "hrv_ms": 52.9, "resting_hr": 51.0,
    }
    api["records"]["workouts"]["workout"] = {
        "api_id": "workout", "cycle_api_id": None,
        "start_utc": "2026-07-01T16:00:00+00:00", "end_utc": "2026-07-01T17:00:00+00:00",
        "api_offset": "+01:00", "start_local_api": "2026-07-01T17:00:00",
        "end_local_api": "2026-07-01T18:00:00", "activity": "Bodybuilding",
        "duration_minutes": 60.0, "strain": 12.0,
    }
    csv = {
        "cycles": [("2026-07-01T08:00:00", "UTC+02:00", None, None, None, 70.0, 52.0, 50.0)],
        "sleeps": [("2026-07-01T08:00:00", "UTC+02:00", "2026-07-01T22:00:00",
                    "2026-07-02T07:00:00", 470.0, False)],
        "workouts": [("2026-07-01T08:00:00", "UTC+02:00", "2026-07-01T18:00:00",
                      "2026-07-01T19:00:00", "Weightlifting", 60.0, 11.0),
                     ("2026-07-03T08:00:00", "UTC+02:00", "2026-07-03T18:00:00",
                      "2026-07-03T19:00:00", "Weightlifting", 60.0, 11.0)],
    }
    from datetime import datetime

    csv["cycles"] = [(datetime.fromisoformat(row[0]), *row[1:]) for row in csv["cycles"]]
    csv["sleeps"] = [(datetime.fromisoformat(row[0]), row[1],
                      datetime.fromisoformat(row[2]), datetime.fromisoformat(row[3]), *row[4:])
                     for row in csv["sleeps"]]
    csv["workouts"] = [(datetime.fromisoformat(row[0]), row[1],
                        datetime.fromisoformat(row[2]), datetime.fromisoformat(row[3]), *row[4:])
                       for row in csv["workouts"]]
    path = tmp_path / "active.duckdb"
    build_database(path, [], csv, api, whoop_api_active=True)
    with connect(path, read_only=True) as db:
        assert db.execute("select cycle_start, recovery, hrv from whoop_cycles").fetchone() == (
            db.execute("select timestamp '2026-07-01 08:00:00'").fetchone()[0], 78.0, 52.9)
        assert db.execute("select sleep_onset, asleep_minutes from whoop_sleeps").fetchone()[1] == 475.5
        assert db.execute("select activity, strain from whoop_workouts").fetchall() == [
            ("Bodybuilding", 12.0)]


def test_api_cutover_requires_candidate(tmp_path):
    import pytest

    with pytest.raises(ValueError, match="Active WHOOP API snapshot is missing"):
        build_database(tmp_path / "missing.duckdb", [], {"cycles": [], "sleeps": [], "workouts": []},
                       whoop_api_active=True)


def test_active_api_uses_pinned_csv_when_manual_import_pointer_changes(tmp_path, monkeypatch):
    import hashlib
    from backend import cloud_web

    class Document:
        exists = True

        def __init__(self, value):
            self.value = value

        def to_dict(self):
            return self.value

    class Reference:
        def __init__(self, data, collection, name, reads):
            self.data, self.collection, self.name, self.reads = data, collection, name, reads

        def get(self):
            self.reads.append((self.collection, self.name))
            return Document(self.data[(self.collection, self.name)])

    class Collection:
        def __init__(self, data, name, reads):
            self.data, self.name, self.reads = data, name, reads

        def document(self, name):
            return Reference(self.data, self.name, name, self.reads)

    class Client:
        def __init__(self, data):
            self.data, self.reads = data, []

        def collection(self, name):
            return Collection(self.data, name, self.reads)

    def snapshot(payload):
        return {"compressed": payload, "sha256": hashlib.sha256(payload).hexdigest()}

    manifest = {"garmin_active": "garmin", "whoop_active": "latest-csv",
                "whoop_api_active": "api", "whoop_api_presentation_csv": "pinned-csv"}
    client = Client({
        ("wearables", "manifest"): manifest,
        ("garmin_snapshots", "garmin"): snapshot(b"g"),
        ("whoop_snapshots", "pinned-csv"): snapshot(b"p"),
        ("whoop_api_snapshots", "api"): snapshot(b"a"),
    })
    builds = []

    def build(path, *_args, **_kwargs):
        builds.append(1)
        path.write_bytes(b"synthetic-model")

    monkeypatch.setattr(cloud_web, "decode_rows", lambda _blob: [])
    monkeypatch.setattr(cloud_web, "decode_batch", lambda _blob: {})
    monkeypatch.setattr(cloud_web, "decode_snapshot", lambda *_args: empty_state())
    monkeypatch.setattr(cloud_web, "build_database", build)
    model = cloud_web.CloudReadModel(client, tmp_path / "read.duckdb")
    model.refresh()
    assert ("whoop_snapshots", "pinned-csv") in client.reads
    assert ("whoop_snapshots", "latest-csv") not in client.reads
    manifest["whoop_active"] = "new-import"
    model.refresh()
    assert len(builds) == 1
