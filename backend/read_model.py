"""Build the DuckDB read model from normalized Garmin rows and a WHOOP API state."""

import json

from .storage import connect, initialize
from .whoop_api_projection import project_api_to_dashboard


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
