from datetime import datetime

import pytest

from backend.whoop_history_match import match_history


def test_history_match_requires_offset_for_shift_and_keeps_api_extra():
    csv = [
        (datetime(2026, 1, 1, 10), datetime(2026, 1, 1, 11), "UTC+01:00"),
        (datetime(2026, 7, 1, 10), datetime(2026, 7, 1, 11), "UTC+02:00"),
    ]
    api = [
        {"api_id": "exact", "start_local_api": "2026-01-01T10:00:00", "end_local_api": "2026-01-01T11:00:00", "api_offset": "+01:00"},
        {"api_id": "shifted", "start_local_api": "2026-07-01T09:00:00", "end_local_api": "2026-07-01T10:00:00", "api_offset": "+01:00"},
        {"api_id": "extra", "start_local_api": "2026-06-15T12:00:00", "end_local_api": "2026-06-15T13:00:00", "api_offset": "+01:00"},
    ]
    assert match_history(api, csv, csv_offset_index=2) == ({0: "exact", 1: "shifted"}, ["extra"])
    with pytest.raises(ValueError, match="senza ID"):
        match_history([{**api[1], "api_offset": "+02:00"}], csv[1:], csv_offset_index=2)


def test_history_match_rejects_two_api_records_for_one_csv_record():
    csv = [(datetime(2026, 7, 1, 10), datetime(2026, 7, 1, 11), "UTC+02:00")]
    api = {"api_id": "a", "start_local_api": "2026-07-01T09:00:00", "end_local_api": "2026-07-01T10:00:00", "api_offset": "+01:00"}
    with pytest.raises(ValueError, match="stesso record CSV"):
        match_history([api, {**api, "api_id": "b"}], csv, csv_offset_index=2)
