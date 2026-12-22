"""Cloud Run WHOOP sync with bounded replay and atomic active-view updates."""

import json
import os
import time
from datetime import datetime, timedelta, timezone

from .cloud_whoop_api import FirestoreWhoopApiStore
from .sync_whoop_candidate import sync_candidate
from .whoop_oauth_refresh import refresh_tokens
from .whoop_sync_lease import FirestoreWhoopLease
from .whoop_token_store import SecretManagerWhoopTokenStore

PROJECT = os.environ.get("WEARABLES_GCP_PROJECT")
REPLAY_DAYS = 30
# Used when an error has no category of its own.
STAGE_CATEGORIES = {
    "configuration": "configuration", "lease": "storage", "read_token": "token_storage",
    "refresh": "invalid_response", "save_token": "token_storage", "sync": "validation_or_storage",
}


def configured_history_start(value):
    """First instant to request from WHOOP, fixed per deployment."""
    if not value:
        raise ValueError("WHOOP_HISTORY_START is missing")
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("WHOOP_HISTORY_START has no timezone")
    return parsed.isoformat()


def sync_start(history_start, cursor, now):
    """Replay recent corrections daily and rescan all history on day one."""
    historical = datetime.fromisoformat(history_start.replace("Z", "+00:00"))
    if not cursor or now.day == 1:
        return historical.isoformat()
    previous = datetime.fromisoformat(cursor.replace("Z", "+00:00"))
    if previous.tzinfo is None or now.tzinfo is None or previous > now:
        raise ValueError("Invalid WHOOP API cursor")
    return max(historical, previous - timedelta(days=REPLAY_DAYS)).isoformat()


def record(store, status, category=None):
    """Status is informative: failing to save it must not fail a good sync."""
    try:
        store.record_attempt(status, category)
    except Exception:
        print(json.dumps({"source": "whoop", "status": "status_not_saved"}))


def main():
    from google.cloud import firestore, secretmanager

    if not PROJECT:
        raise SystemExit("Set WEARABLES_GCP_PROJECT before the cloud sync")

    started = time.monotonic()
    lease = None
    owner = None
    store = None
    stage = "configuration"
    try:
        history_start = configured_history_start(os.environ.get("WHOOP_HISTORY_START"))
        config = json.loads(os.environ["WHOOP_OAUTH_CLIENT"])
        stage = "lease"
        client = firestore.Client(project=PROJECT)
        lease = FirestoreWhoopLease(client)
        owner = lease.acquire()
        store = FirestoreWhoopApiStore(client)
        record(store, "running")
        stage = "sync"
        secret_client = secretmanager.SecretManagerServiceClient()
        token_store = SecretManagerWhoopTokenStore(secret_client, project=PROJECT)
        _, state = store.read_candidate()
        end = datetime.now(timezone.utc)
        start = sync_start(history_start, state["cursor_end_utc"], end)
        stage = "read_token"
        old_version, old_token = token_store.read_latest()
        stage = "refresh"
        tokens = refresh_tokens(config["client_id"], config["client_secret"], old_token)
        stage = "save_token"
        token_store.rotate(old_version, tokens["refresh_token"])
        stage = "sync"
        counts = sync_candidate(tokens["access_token"], store,
                                start_utc=start, end_utc=end.isoformat())
        record(store, "ok")
        print(json.dumps({"source": "whoop", "status": "ok",
                          "read": counts["read"], "stored": counts["stored"],
                          "duration_seconds": round(time.monotonic() - started, 3)}))
    except Exception as error:
        category = getattr(error, "category", None) or STAGE_CATEGORIES[stage]
        if store is not None:
            record(store, "failed", category)
        print(json.dumps({"severity": "ERROR", "source": "whoop", "status": "failed",
                          "error_category": category, "stage": stage,
                          "duration_seconds": round(time.monotonic() - started, 3)}))
        raise SystemExit(1) from None
    finally:
        if lease is not None and owner is not None:
            try:
                lease.release(owner)
            except Exception:
                # The lease expires; token values and provider errors stay out of logs.
                pass


if __name__ == "__main__":
    main()
