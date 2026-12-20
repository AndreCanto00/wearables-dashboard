"""Cloud Run WHOOP sync with bounded replay and atomic active-view updates."""

import hashlib
import json
import os
import time
from datetime import datetime, timedelta, timezone

from .cloud_whoop import decode_batch
from .cloud_whoop_api import FirestoreWhoopApiStore
from .sync_whoop_candidate import sync_candidate
from .whoop_oauth_refresh import refresh_tokens
from .whoop_sync_lease import FirestoreWhoopLease
from .whoop_token_store import SecretManagerWhoopTokenStore

PROJECT = os.environ.get("WEARABLES_GCP_PROJECT")
REPLAY_DAYS = 30


def history_start_from_csv(batch):
    starts = [row[0] for kind in ("cycles", "sleeps", "workouts") for row in batch[kind]]
    if not starts:
        raise ValueError("WHOOP CSV history is empty")
    return (min(starts).date() - timedelta(days=2)).isoformat() + "T00:00:00Z"


def cloud_history_start(client):
    manifest = client.collection("wearables").document("manifest").get()
    if not manifest.exists:
        raise ValueError("WHOOP manifest is missing")
    active = manifest.to_dict().get("whoop_active")
    if not active:
        raise ValueError("WHOOP CSV snapshot is missing")
    snapshot = client.collection("whoop_snapshots").document(active).get()
    if not snapshot.exists:
        raise ValueError("WHOOP CSV snapshot is missing")
    value = snapshot.to_dict()
    compressed = value.get("compressed")
    if not isinstance(compressed, bytes) or hashlib.sha256(compressed).hexdigest() != value.get("sha256"):
        raise ValueError("Invalid WHOOP CSV checksum")
    return history_start_from_csv(decode_batch(compressed))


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
        client = firestore.Client(project=PROJECT)
        lease = FirestoreWhoopLease(client)
        owner = lease.acquire()
        config = json.loads(os.environ["WHOOP_OAUTH_CLIENT"])
        secret_client = secretmanager.SecretManagerServiceClient()
        token_store = SecretManagerWhoopTokenStore(secret_client, project=PROJECT)
        store = FirestoreWhoopApiStore(client)
        _, state = store.read_candidate()
        end = datetime.now(timezone.utc)
        start = sync_start(cloud_history_start(client), state["cursor_end_utc"], end)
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
