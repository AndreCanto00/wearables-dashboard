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


def main():
    from google.cloud import firestore, secretmanager

    if not PROJECT:
        raise SystemExit("Set WEARABLES_GCP_PROJECT before the cloud sync")

    started = time.monotonic()
    lease = None
    owner = None
    status = "failed"
    category = None
    try:
        history_start = configured_history_start(os.environ.get("WHOOP_HISTORY_START"))
        client = firestore.Client(project=PROJECT)
        lease = FirestoreWhoopLease(client)
        owner = lease.acquire()
        config = json.loads(os.environ["WHOOP_OAUTH_CLIENT"])
        secret_client = secretmanager.SecretManagerServiceClient()
        token_store = SecretManagerWhoopTokenStore(secret_client, project=PROJECT)
        store = FirestoreWhoopApiStore(client)
        _, state = store.read_candidate()
        end = datetime.now(timezone.utc)
        start = sync_start(history_start, state["cursor_end_utc"], end)
        old_version, old_token = token_store.read_latest()
        tokens = refresh_tokens(config["client_id"], config["client_secret"], old_token)
        token_store.rotate(old_version, tokens["refresh_token"])
        counts = sync_candidate(tokens["access_token"], store,
                                start_utc=start, end_utc=end.isoformat())
        status = "ok"
        print(json.dumps({"source": "whoop", "status": status,
                          "read": counts["read"], "stored": counts["stored"],
                          "duration_seconds": round(time.monotonic() - started, 3)}))
    except Exception:
        category = "validation_or_storage"
        print(json.dumps({"source": "whoop", "status": status, "error_category": category,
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
