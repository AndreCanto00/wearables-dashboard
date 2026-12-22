from datetime import date, datetime, timedelta, timezone

import duckdb
import pytest

from backend.read_model import insert

COLUMNS = "id BIGINT PRIMARY KEY, value DOUBLE, name VARCHAR, nap BOOLEAN, starts_at TIMESTAMP, starts_at_utc TIMESTAMPTZ, day DATE"


def rows(count):
    zone = timezone(timedelta(hours=9))
    return [(
        2**53 + number, None if number % 3 else 0.1 + number / 7, ["it's", 'a "quote"', "", "null", None, "è"][number % 6],
        number % 2 == 0, datetime(2026, 3, 29, 2, 30, 0, 123000) + timedelta(hours=number),
        datetime(2026, 3, 29, 2, 30, tzinfo=zone) + timedelta(hours=number), date(2026, 1, 1) + timedelta(days=number),
    ) for number in range(count)]


@pytest.mark.parametrize("count", [0, 1, 500])
def test_json_insert_equals_bound_values(count):
    """Types, missing values, text and time zones must survive the JSON step."""
    with duckdb.connect() as database:
        for table in ("bound", "through_json"):
            database.execute(f"CREATE TABLE {table} ({COLUMNS})")
        if count:
            database.executemany("INSERT INTO bound VALUES (?, ?, ?, ?, ?, ?, ?)", rows(count))
        insert(database, "through_json", rows(count))
        assert database.execute("SELECT count(*) FROM through_json").fetchone() == (count,)
        assert database.execute("(FROM bound EXCEPT FROM through_json) UNION ALL (FROM through_json EXCEPT FROM bound)"
                                ).fetchall() == []


def test_invalid_rows_are_refused():
    with duckdb.connect() as database:
        database.execute("CREATE TABLE sample (id BIGINT PRIMARY KEY, name VARCHAR NOT NULL)")
        for bad in ([(1, None)], [(1, "a"), (1, "b")], [("x", "a")]):
            with pytest.raises(duckdb.Error):
                insert(database, "sample", bad)
        with pytest.raises(ValueError):
            insert(database, "sample", [(float("nan"), "a")])
