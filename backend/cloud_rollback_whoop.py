"""Return the private dashboard to the previous WHOOP API snapshot."""

import argparse

from infra.gcp.guard import PROJECT
from infra.gcp.guard import main as guard

from .cloud_whoop_api import FirestoreWhoopApiStore
from .whoop_sync_lease import FirestoreWhoopLease


def rollback(client, *, lease_class=FirestoreWhoopLease, store_class=FirestoreWhoopApiStore):
    lease = lease_class(client)
    owner = lease.acquire()
    try:
        store = store_class(client)
        version, _ = store.read_candidate()
        store.rollback(expected_version=version)
    finally:
        lease.release(owner)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--confirm-rollback", action="store_true")
    if not parser.parse_args().confirm_rollback:
        parser.exit(2, "--confirm-rollback is required; no changes were made.\n")
    guard()
    from google.cloud import firestore

    rollback(firestore.Client(project=PROJECT))
    print("Previous WHOOP API snapshot restored; the next sync resumes from its cursor.")


if __name__ == "__main__":
    main()
