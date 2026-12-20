"""Import the first private Garmin snapshot after explicit deploy approval."""

import argparse
import json
import os
from pathlib import Path

from .snapshot_garmin import DEFAULT_OUTPUT, MAX_COMPRESSED, decode_rows

PROJECT = os.environ.get("WEARABLES_GCP_PROJECT")
ROOT = Path(__file__).resolve().parents[1]


def read_private_snapshot(path):
    path = path.expanduser().resolve(strict=True)
    if path.is_relative_to(ROOT):
        raise ValueError("Lo snapshot personale deve stare fuori dal progetto")
    if not path.is_file() or path.stat().st_size > MAX_COMPRESSED:
        raise ValueError("Snapshot Garmin mancante o troppo grande")
    if path.stat().st_uid != os.getuid() or path.stat().st_mode & 0o077:
        raise ValueError("Snapshot Garmin non privato: richiesti proprietario corrente e permessi 0600")
    content = path.read_bytes()
    decode_rows(content)
    return content


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--confirm-transfer", action="store_true",
                        help="Usare solo dopo l'approvazione del trasferimento personale a GCP")
    args = parser.parse_args()
    if not args.confirm_transfer:
        parser.error("Manca --confirm-transfer: nessun dato è stato inviato")
    try:
        content = read_private_snapshot(args.snapshot)
    except (OSError, ValueError) as error:
        parser.error(str(error))

    # This guard verifies both the gcloud account and the actual ADC identity
    # before the first Firestore call. It never prints tokens or billing IDs.
    from infra.gcp.guard import main as verify_cloud_identity

    verify_cloud_identity()
    from google.cloud import firestore
    from .cloud_garmin import FirestoreGarminStore

    result = FirestoreGarminStore(firestore.Client(project=PROJECT)).bootstrap(content)
    print(json.dumps({"status": "imported", **result}))


if __name__ == "__main__":
    main()
