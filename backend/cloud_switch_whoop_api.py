"""Switch the private WHOOP dashboard between verified API and retained CSV data."""

import argparse
import hashlib
from datetime import datetime

from infra.gcp.guard import PROJECT, main as guard

from .cloud_whoop import decode_batch
from .cloud_whoop_api import FirestoreWhoopApiStore
from .whoop_api_projection import project_api_to_dashboard
from .whoop_history_match import match_history


def verify_candidate(client, store):
    manifest = client.collection("wearables").document("manifest").get().to_dict()
    if not manifest or not manifest.get("whoop_active"):
        raise ValueError("WHOOP CSV snapshot is missing")
    csv = client.collection("whoop_snapshots").document(manifest["whoop_active"]).get()
    if not csv.exists:
        raise ValueError("WHOOP CSV snapshot is missing")
    data = csv.to_dict()
    blob = data.get("compressed")
    if not isinstance(blob, bytes) or hashlib.sha256(blob).hexdigest() != data.get("sha256"):
        raise ValueError("Invalid WHOOP CSV checksum")
    batch = decode_batch(blob)
    version, state = store.read_candidate()
    if version < 1:
        raise ValueError("WHOOP API candidate is missing")
    records = state["records"]
    cycle_keys = {(datetime.fromisoformat(row["start_local_api"]).replace(microsecond=0),
                   row["api_offset"]) for row in records["cycles"].values()}
    csv_keys = {(row[0], row[1].removeprefix("UTC").replace("Z", "+00:00"))
                for row in batch["cycles"]}
    if len(csv_keys) != len(batch["cycles"]) or not csv_keys.issubset(cycle_keys):
        raise ValueError("CSV cycles lack a unique API match")
    for kind, offset in (("sleeps", 2), ("workouts", 2)):
        rows = [(row[2], row[3], row[1]) for row in batch[kind]]
        match_history(records[kind].values(), rows, csv_offset_index=offset)
    # This also checks API references and the uniqueness of the dashboard keys.
    project_api_to_dashboard(state, batch)
    return version


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--activate", action="store_true")
    action.add_argument("--rollback", action="store_true")
    args = parser.parse_args()
    guard()
    from google.cloud import firestore

    client = firestore.Client(project=PROJECT)
    store = FirestoreWhoopApiStore(client)
    if args.activate:
        version = verify_candidate(client, store)
        store.activate_candidate(expected_version=version)
        print("WHOOP API is active in the private dashboard; CSV is retained for rollback.")
    else:
        store.rollback_active()
        print("WHOOP CSV view restored; API candidate retained.")


if __name__ == "__main__":
    main()
