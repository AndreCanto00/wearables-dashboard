"""Owner-initiated deletion of active/candidate WHOOP API data and credentials."""

import argparse
import json
import subprocess

from infra.gcp.guard import ACCOUNT, PROJECT
from infra.gcp.guard import main as guard

from .cloud_whoop_api import FirestoreWhoopApiStore
from .whoop_sync_lease import FirestoreWhoopLease
from .whoop_token_store import destroy_secret_versions


def require_scheduler_stopped(*, run=subprocess.run):
    result = run([
        "gcloud", "scheduler", "jobs", "list", "--location=europe-west1",
        f"--project={PROJECT}", f"--account={ACCOUNT}", "--format=json",
    ], capture_output=True, text=True, timeout=30, check=True)
    jobs = json.loads(result.stdout)
    for job in jobs:
        if job.get("name", "").endswith("/jobs/wearables-whoop-1000") and job.get("state") != "PAUSED":
            raise RuntimeError("Pause WHOOP Scheduler before deletion")


def delete_candidate(client, secrets_client, *, lease_class=FirestoreWhoopLease,
                     store_class=FirestoreWhoopApiStore, destroy=destroy_secret_versions):
    lease = lease_class(client)
    owner = lease.acquire()
    try:
        store = store_class(client)
        version, _ = store.read_candidate()
        snapshots = store.purge_all(expected_version=version)
        versions = sum(destroy(secrets_client, project=PROJECT, secret=name)
                       for name in ("whoop-oauth-client", "whoop-refresh-token"))
        return {"snapshots_deleted": snapshots, "secret_versions_destroyed": versions}
    finally:
        lease.release(owner)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--confirm-delete", action="store_true")
    args = parser.parse_args()
    if not args.confirm_delete:
        parser.exit(2, "--confirm-delete is required; no changes were made.\n")
    guard()
    require_scheduler_stopped()
    from google.cloud import firestore, secretmanager
    result = delete_candidate(firestore.Client(project=PROJECT),
                              secretmanager.SecretManagerServiceClient())
    print(json.dumps({"source": "whoop_api", "status": "deleted", **result}))


if __name__ == "__main__":
    main()
