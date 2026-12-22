"""Build the DuckDB read model from normalized Garmin rows and a WHOOP API state."""

from .storage import connect, initialize, insert
from .whoop_api_projection import project_api_to_dashboard


def build_database(path, garmin_rows, whoop_state=None, *, garmin_cursor=None, travel=()):
    """Write a complete database; the caller decides when it becomes visible."""
    with connect(path) as database:
        initialize(database)
        # One transaction: a commit per row doubles the build time.
        database.begin()
        insert(database, "garmin_activities", garmin_rows)
        if garmin_cursor:
            database.execute(
                "INSERT INTO garmin_sync_state VALUES ('garmin', ?, NULL, 0)", [garmin_cursor],
            )
        tables = project_api_to_dashboard(whoop_state, travel) if whoop_state else {}
        for kind, rows in tables.items():
            insert(database, f"whoop_{kind}", rows)
        database.commit()
