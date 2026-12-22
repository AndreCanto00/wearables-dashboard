"""Build the DuckDB read model from normalized Garmin rows and a WHOOP API state."""

from .storage import connect, initialize
from .whoop_api_projection import project_api_to_dashboard


def build_database(path, garmin_rows, whoop_state=None, *, garmin_cursor=None, travel=()):
    """Write a complete database; the caller decides when it becomes visible."""
    with connect(path) as database:
        initialize(database)
        # One transaction: a commit per row doubles the build time.
        database.begin()
        if garmin_rows:
            database.executemany(
                "INSERT INTO garmin_activities VALUES (?, ?, ?, ?, ?, ?, ?, ?)", garmin_rows,
            )
        if garmin_cursor:
            database.execute(
                "INSERT INTO garmin_sync_state VALUES ('garmin', ?, NULL, 0)", [garmin_cursor],
            )
        tables = project_api_to_dashboard(whoop_state, travel) if whoop_state else {}
        for kind, rows in tables.items():
            if rows:
                placeholders = ", ".join("?" for _ in rows[0])
                database.executemany(f"INSERT INTO whoop_{kind} VALUES ({placeholders})", rows)
        database.commit()
