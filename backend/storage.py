import json
import os
from pathlib import Path

import duckdb

DEFAULT_DATABASE = Path.home() / ".local/share/wearables-dashboard/wearables.duckdb"


def database_path():
    return Path(os.environ.get("WEARABLES_DATABASE", DEFAULT_DATABASE)).expanduser()


def initialize(connection):
    connection.execute("""
        CREATE TABLE IF NOT EXISTS whoop_cycles (
            cycle_start TIMESTAMP NOT NULL,
            cycle_timezone VARCHAR NOT NULL,
            cycle_end TIMESTAMP,
            sleep_onset TIMESTAMP,
            wake_onset TIMESTAMP,
            recovery DOUBLE,
            hrv DOUBLE,
            resting_hr DOUBLE,
            PRIMARY KEY (cycle_start, cycle_timezone)
        );
        CREATE TABLE IF NOT EXISTS whoop_sleeps (
            cycle_start TIMESTAMP NOT NULL,
            cycle_timezone VARCHAR NOT NULL,
            sleep_onset TIMESTAMP NOT NULL,
            wake_onset TIMESTAMP NOT NULL,
            asleep_minutes DOUBLE,
            nap BOOLEAN NOT NULL,
            PRIMARY KEY (cycle_start, cycle_timezone, sleep_onset, wake_onset)
        );
        CREATE TABLE IF NOT EXISTS whoop_workouts (
            cycle_start TIMESTAMP NOT NULL,
            cycle_timezone VARCHAR NOT NULL,
            workout_start TIMESTAMP NOT NULL,
            workout_end TIMESTAMP NOT NULL,
            activity VARCHAR NOT NULL,
            duration DOUBLE NOT NULL,
            strain DOUBLE,
            PRIMARY KEY (cycle_start, cycle_timezone, workout_start, workout_end, activity)
        );
        CREATE TABLE IF NOT EXISTS garmin_activities (
            activity_id BIGINT PRIMARY KEY,
            activity_type VARCHAR NOT NULL,
            sport_type VARCHAR,
            starts_at TIMESTAMP NOT NULL,
            starts_at_utc TIMESTAMPTZ NOT NULL,
            duration_seconds DOUBLE,
            distance_meters DOUBLE,
            average_hr DOUBLE
        );
        CREATE TABLE IF NOT EXISTS garmin_sync_state (
            name VARCHAR PRIMARY KEY,
            cursor_date DATE,
            last_success TIMESTAMPTZ,
            version BIGINT NOT NULL DEFAULT 0
        );
    """)


def connect(path=None, *, read_only=False):
    return duckdb.connect(str(path or database_path()), read_only=read_only)


def insert(database, table, rows):
    """Insert all rows through one JSON parameter.

    DuckDB looks for pandas twice for every bound value. It is not installed in
    the cloud image, so thousands of values meant thousands of failed searches.
    """
    if rows:
        columns = ", ".join(f"item->>{index}" for index in range(len(rows[0])))
        database.execute(
            f"INSERT INTO {table} SELECT {columns} FROM (SELECT unnest(?::JSON[]) AS item)",
            [json.dumps(rows, default=str, allow_nan=False)],
        )
