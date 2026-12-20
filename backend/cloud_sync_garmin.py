"""Cloud Run Job entry point. Requires a private snapshot bootstrap first."""

import json
import os
import time
from datetime import datetime

from .cloud_garmin import FirestoreGarminStore, sync_cloud
from .import_garmin import ROME


def main():
    from garmin_personal_api import GarminPersonalApiClient, PersonalApiAuthenticator, resolve_api_key
    from google.cloud import firestore

    started = time.monotonic()
    store = FirestoreGarminStore(firestore.Client(project=os.environ["WEARABLES_GCP_PROJECT"]))
    store.record_attempt("running")
    try:
        key = resolve_api_key()
        with PersonalApiAuthenticator(bearer_token_cache_file="/tmp/garmin-personal-token.json") as auth:
            token = auth.obtain_token(key)
        with GarminPersonalApiClient(token.access_token) as client:
            counts = sync_cloud(client, store, end=datetime.now(ROME).date())
        store.record_attempt("ok")
        print(json.dumps({"source": "garmin", "status": "ok", **counts,
                          "duration_seconds": round(time.monotonic() - started, 3)}))
    except Exception as error:
        status = getattr(error, "status_code", None)
        category = "credential" if status in (401, 403) else "rate_limit" if status == 429 else "transient" if status in (500, 502, 503, 504) else "validation_or_storage"
        store.record_attempt("failed", category)
        print(json.dumps({"source": "garmin", "status": "failed", "error_category": category,
                          "duration_seconds": round(time.monotonic() - started, 3)}))
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
