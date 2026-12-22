import gzip
import hashlib
import json

import pytest
from test_garmin_sync import db_with_archive

from backend.snapshot_garmin import export_snapshot


def test_snapshot_is_minimal_deterministic_and_private(tmp_path):
    db_path = tmp_path / "sample.duckdb"
    db_with_archive(db_path)
    target = tmp_path / "private" / "snapshot.json.gz"
    first = export_snapshot(db_path, target)
    content = target.read_bytes()
    second = export_snapshot(db_path, target)
    assert first == second
    assert first["sha256"] == hashlib.sha256(content).hexdigest()
    assert target.stat().st_mode & 0o777 == 0o600
    decoded = json.loads(gzip.decompress(content))
    assert set(decoded) == {"schema_version", "source", "records"}
    assert decoded["records"][0][0] == 1001
    assert len(decoded["records"][0]) == 8


def test_personal_snapshot_cannot_be_written_under_project(tmp_path):
    db_path = tmp_path / "sample.duckdb"
    db_with_archive(db_path)
    with pytest.raises(ValueError, match="outside the project"):
        export_snapshot(db_path, __import__("pathlib").Path(__file__).parents[1] / "unsafe.gz")
