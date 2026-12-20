"""Materialize a normalized WHOOP API snapshot into separate DuckDB tables."""


def materialize_api_snapshot(connection, state):
    connection.execute("""
        CREATE TABLE whoop_api_cycles (
            api_id VARCHAR PRIMARY KEY, start_utc TIMESTAMPTZ NOT NULL,
            end_utc TIMESTAMPTZ, api_offset VARCHAR NOT NULL,
            start_local_api TIMESTAMP NOT NULL, end_local_api TIMESTAMP
        );
        CREATE TABLE whoop_api_recovery (
            api_id VARCHAR PRIMARY KEY, cycle_api_id VARCHAR NOT NULL,
            sleep_api_id VARCHAR NOT NULL, recovery DOUBLE, hrv_ms DOUBLE, resting_hr DOUBLE
        );
        CREATE TABLE whoop_api_sleeps (
            api_id VARCHAR PRIMARY KEY, cycle_api_id VARCHAR NOT NULL,
            start_utc TIMESTAMPTZ NOT NULL, end_utc TIMESTAMPTZ NOT NULL,
            api_offset VARCHAR NOT NULL, start_local_api TIMESTAMP NOT NULL,
            end_local_api TIMESTAMP NOT NULL, nap BOOLEAN NOT NULL, asleep_minutes DOUBLE
        );
        CREATE TABLE whoop_api_workouts (
            api_id VARCHAR PRIMARY KEY, cycle_api_id VARCHAR,
            start_utc TIMESTAMPTZ NOT NULL, end_utc TIMESTAMPTZ NOT NULL,
            api_offset VARCHAR NOT NULL, start_local_api TIMESTAMP NOT NULL,
            end_local_api TIMESTAMP NOT NULL, activity VARCHAR NOT NULL,
            duration_minutes DOUBLE NOT NULL, strain DOUBLE
        );
    """)
    columns = {
        "cycles": ("api_id", "start_utc", "end_utc", "api_offset", "start_local_api", "end_local_api"),
        "recovery": ("api_id", "cycle_api_id", "sleep_api_id", "recovery", "hrv_ms", "resting_hr"),
        "sleeps": ("api_id", "cycle_api_id", "start_utc", "end_utc", "api_offset", "start_local_api", "end_local_api", "nap", "asleep_minutes"),
        "workouts": ("api_id", "cycle_api_id", "start_utc", "end_utc", "api_offset", "start_local_api", "end_local_api", "activity", "duration_minutes", "strain"),
    }
    for kind, fields in columns.items():
        rows = [tuple(row[field] for field in fields) for row in state["records"][kind].values()]
        if rows:
            placeholders = ", ".join("?" for _ in fields)
            connection.executemany(f"INSERT INTO whoop_api_{kind} VALUES ({placeholders})", rows)
