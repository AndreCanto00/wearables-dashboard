"""Compare the Garmin Personal API with the local archive in read-only mode."""

import argparse
import json
import math
import time
from datetime import date, datetime, timedelta, timezone
from functools import partial
from zoneinfo import ZoneInfo

from .garmin import garmin_coverage
from .storage import connect, database_path
from .weekly import current_day

TRANSIENT_STATUSES = (429, 500, 502, 503, 504)
# Quick retries all failed on days when Garmin returned server errors for over a minute.
RETRY_DELAYS = (5, 15, 30, 45)


def connection_failed(error):
    """Tell a dropped connection or timeout from invalid content.

    Errors from requests are OSErrors; those about content are also ValueErrors.
    """
    return isinstance(error, OSError) and not isinstance(error, ValueError)


def with_retries(call, *, sleep=time.sleep):
    """Repeat one Garmin request after a temporary failure."""
    for delay in RETRY_DELAYS:
        try:
            return call()
        except Exception as error:
            if getattr(error, "status_code", None) not in TRANSIENT_STATUSES and not connection_failed(error):
                raise
            retry_after = getattr(error, "retry_after", None)
            sleep(delay if retry_after is None else min(60, max(0, float(retry_after))))
    return call()


def fetch_recent(client, start, end, *, sleep=time.sleep):
    activities: dict = {}
    for page_number in range(100):
        page = with_retries(partial(client.search_activities, start=page_number * 20, limit=20,
                                    start_date=start, end_date=end), sleep=sleep)
        if page == []:
            return activities
        if not isinstance(page, list) or not all(isinstance(item, dict) for item in page):
            raise ValueError("Garmin search did not return an activity list.")
        for item in page:
            activity_id = item.get("activityId")
            if type(activity_id) is not int or activity_id <= 0 or activity_id in activities:
                raise ValueError("Missing, invalid, or repeated Garmin activity ID during pagination.")
            activities[activity_id] = item
    raise ValueError("Page limit reached. Reduce the date range.")


def api_times(raw):
    """Return API timestamps only when their representation is unambiguous."""
    utc_raw = raw.get("startTimeGMT")
    local_raw = raw.get("startTimeLocal")
    if not isinstance(utc_raw, str) or not isinstance(local_raw, str):
        return None, None
    try:
        utc = datetime.fromisoformat(utc_raw.replace("Z", "+00:00"))
        local = datetime.fromisoformat(local_raw)
    except ValueError:
        return None, None
    if utc.tzinfo is None:
        utc = utc.replace(tzinfo=timezone.utc)
    if local.tzinfo is not None:
        local = local.replace(tzinfo=None)
    return utc.astimezone(timezone.utc), local


def measured_units(values, factors):
    pairs = [
        (remote, stored) for remote, stored in values
        if type(remote) in (float, int) and math.isfinite(remote) and remote > 0
        and stored is not None and stored > 0
    ]
    return {
        "positive_pairs": len(pairs),
        "matches_by_unit": {
            name: sum(math.isclose(remote * factor, stored, rel_tol=0.005, abs_tol=0.2) for remote, stored in pairs)
            for name, factor in factors.items()
        },
    }


def compare_archive(activities, connection):
    matching = connection.execute("""
        SELECT activity_id, distance_meters, duration_seconds, starts_at_utc, starts_at
        FROM garmin_activities
        WHERE activity_id IN (SELECT unnest(?::BIGINT[]))
    """, [list(activities)]).fetchall()
    time_pairs = [(api_times(activities[key]), stored_utc, stored_local)
                  for key, _, _, stored_utc, stored_local in matching]
    comparable = [(remote, local, stored_utc, stored_local)
                  for (remote, local), stored_utc, stored_local in time_pairs
                  if remote is not None and local is not None]
    return {
        "api_rows": len(activities),
        "matching_ids": len(matching),
        "api_only_ids": len(activities) - len(matching),
        "distance": measured_units(
            [(activities[key].get("distance"), meters) for key, meters, _, _, _ in matching],
            {"meters": 1, "centimeters": 0.01},
        ),
        "duration": measured_units(
            [(activities[key].get("duration"), seconds) for key, _, seconds, _, _ in matching],
            {"seconds": 1, "milliseconds": 0.001},
        ),
        "time": {
            "comparable_pairs": len(comparable),
            "utc_matches": sum(abs((remote - stored_utc).total_seconds()) <= 1 for remote, _, stored_utc, _ in comparable),
            "local_matches": sum(abs((local - stored_local).total_seconds()) <= 1 for _, local, _, stored_local in comparable),
            "rome_matches": sum(abs((remote.astimezone(ZoneInfo("Europe/Rome")).replace(tzinfo=None) - stored_local).total_seconds()) <= 1 for remote, _, _, stored_local in comparable),
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--days", type=int, default=14)
    parser.add_argument("--start", type=date.fromisoformat)
    parser.add_argument("--end", type=date.fromisoformat)
    options = parser.parse_args()
    if bool(options.start) != bool(options.end):
        parser.error("Pass --start and --end together.")
    if not 1 <= options.days <= 90:
        parser.error("--days must be between 1 and 90.")
    if not database_path().is_file():
        parser.exit(1, "Import a Garmin archive before verification.\n")
    with connect(read_only=True) as db:
        if not garmin_coverage(db):
            parser.exit(1, "The local database contains no Garmin activities.\n")

    try:
        from garmin_personal_api import (
            GarminPersonalApiClient,
            GarminPersonalApiError,
            PersonalApiAuthenticator,
            resolve_api_key,
        )
    except ImportError:
        parser.exit(1, "Use uv run --with garmin-connect-personal-api-python python -m backend.probe_garmin.\n")

    try:
        key = resolve_api_key()
    except (GarminPersonalApiError, OSError):
        parser.exit(1, "Garmin key is missing or unreadable. Configure it locally before verification.\n")

    end = options.end or current_day()
    start = options.start or end - timedelta(days=options.days - 1)
    if start > end or (end - start).days >= 90:
        parser.error("The window must cover 1 to 90 days.")
    try:
        with PersonalApiAuthenticator() as authenticator:
            token = authenticator.obtain_token(key)
        with GarminPersonalApiClient(token.access_token) as client:
            activities = fetch_recent(client, start, end)
    except GarminPersonalApiError as error:
        status = getattr(error, "status_code", None)
        parser.exit(1, f"Garmin API verification failed (HTTP {status or 'unavailable'}).\n")
    except ValueError as error:
        parser.exit(1, f"{error}\n")

    with connect(read_only=True) as db:
        result = compare_archive(activities, db)
    print(json.dumps({"start": start.isoformat(), "end": end.isoformat(), **result}, indent=2))


if __name__ == "__main__":
    main()
