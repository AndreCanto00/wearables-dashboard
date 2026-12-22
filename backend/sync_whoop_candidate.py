"""Build a WHOOP API candidate snapshot only after complete collection reads."""

from .whoop_api_snapshot import encode_snapshot
from .whoop_api_window import apply_complete_window
from .whoop_client import COLLECTIONS as API_PATHS
from .whoop_client import collection


def sync_candidate(token, store, *, start_utc, end_utc, fetch=collection):
    version, previous = store.read_candidate()
    raw = {}
    for kind, path in API_PATHS.items():
        raw[kind] = fetch(token, kind, path, start_utc, end_utc, max_pages=100)
    candidate = apply_complete_window(
        previous, raw, end_utc=end_utc,
        complete={kind: True for kind in API_PATHS},
    )
    compressed, checksum = encode_snapshot(candidate)
    counts = store.publish_candidate(
        expected_version=version, compressed=compressed, checksum=checksum,
    )
    return {"read": {kind: len(rows) for kind, rows in raw.items()}, "stored": counts}
