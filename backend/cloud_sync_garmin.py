"""Cloud Run Job entry point. Requires a private snapshot bootstrap first."""

import json
import os
import time
from datetime import datetime

from .cloud_garmin import FirestoreGarminStore, sync_cloud
from .import_garmin import ROME
from .probe_garmin import connection_failed, with_retries


def error_category(error):
    status = getattr(error, "status_code", None)
    if status in (401, 403):
        return "credential"
    if status == 429:
        return "rate_limit"
    if status in (500, 502, 503, 504) or connection_failed(error):
        return "transient"
    return "validation_or_storage"


def record(store, status, category=None):
    """Status is informative: failing to save it must not fail a good sync."""
    try:
        store.record_attempt(status, category)
    except Exception:
        print(json.dumps({"source": "garmin", "status": "status_not_saved"}))


def main():
    from garmin_personal_api import GarminPersonalApiClient, PersonalApiAuthenticator, resolve_api_key
    from google.cloud import firestore

    started = time.monotonic()
    store = FirestoreGarminStore(firestore.Client(project=os.environ["WEARABLES_GCP_PROJECT"]))
    record(store, "running")
    stage = "login"
    try:
        key = resolve_api_key()
        with PersonalApiAuthenticator(bearer_token_cache_file="/tmp/garmin-personal-token.json") as auth:
            token = with_retries(lambda: auth.obtain_token(key))
        stage = "sync"
        with GarminPersonalApiClient(token.access_token) as client:
            counts = sync_cloud(client, store, end=datetime.now(ROME).date())
        record(store, "ok")
        print(json.dumps({"source": "garmin", "status": "ok", **counts,
                          "duration_seconds": round(time.monotonic() - started, 3)}))
    except Exception as error:
        category = error_category(error)
        record(store, "failed", category)
        # The error text may hold provider data, so only its status and type are logged.
        print(json.dumps({"severity": "ERROR", "source": "garmin", "status": "failed", "error_category": category,
                          "stage": stage, "http_status": getattr(error, "status_code", None),
                          "error_type": type(error).__name__,
                          "duration_seconds": round(time.monotonic() - started, 3)}))
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
