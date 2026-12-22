"""Private Cloud Run entry point backed by the active Firestore snapshots."""

import hashlib
import os
import tempfile
import threading
from pathlib import Path

from fastapi.responses import JSONResponse

from .api import app
from .read_model import build_database
from .snapshot_garmin import decode_rows
from .whoop_api_projection import parse_travel
from .whoop_api_snapshot import decode_snapshot

DATABASE = Path("/tmp/wearables-private.duckdb")


class CloudReadModel:
    def __init__(self, client, path=DATABASE):
        self.client = client
        self.path = Path(path)
        self.active = None
        self.lock = threading.Lock()

    def refresh(self):
        with self.lock:
            manifest = self.client.collection("wearables").document("manifest").get()
            if not manifest.exists:
                raise ValueError("Garmin manifest is missing")
            state = manifest.to_dict()
            identifier = state.get("garmin_active")
            if not identifier:
                raise ValueError("Garmin snapshot is missing")
            api_identifier = state.get("whoop_api_active")
            version = (identifier, state.get("garmin_cursor"), api_identifier)
            if version == self.active and self.path.is_file():
                return
            snapshot = self.client.collection("garmin_snapshots").document(identifier).get()
            if not snapshot.exists:
                raise ValueError("Active Garmin snapshot is missing")
            data = snapshot.to_dict()
            compressed = data.get("compressed")
            if not isinstance(compressed, bytes) or hashlib.sha256(compressed).hexdigest() != data.get("sha256"):
                raise ValueError("Invalid Garmin snapshot checksum")
            rows = decode_rows(compressed)
            whoop_api_state = None
            if api_identifier:
                api = self.client.collection("whoop_api_snapshots").document(api_identifier).get()
                if not api.exists:
                    raise ValueError("Active WHOOP API snapshot is missing")
                api_data = api.to_dict()
                whoop_api_state = decode_snapshot(api_data.get("compressed"), api_data.get("sha256"))
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(prefix=".wearables-", dir=self.path.parent) as folder:
                temporary = Path(folder) / "read-model.duckdb"
                build_database(temporary, rows, whoop_api_state,
                               garmin_cursor=state.get("garmin_cursor"),
                               travel=parse_travel(os.environ.get("WEARABLES_TRAVEL")))
                os.chmod(temporary, 0o600)
                os.replace(temporary, self.path)
                os.environ["WEARABLES_DATABASE"] = str(self.path)
                self.active = version


model = None


@app.middleware("http")
async def refresh_private_read_model(request, call_next):
    # Status reads the manifest directly and must not wait for a cold start.
    if request.url.path.startswith("/api/") and request.url.path != "/api/source-status":
        global model
        if model is None:
            from google.cloud import firestore
            model = CloudReadModel(firestore.Client(project=os.environ["WEARABLES_GCP_PROJECT"]))
        try:
            model.refresh()
        except Exception:
            # Keep source records and credentials out of HTTP responses.
            return JSONResponse({"detail": "Private data temporarily unavailable"}, status_code=503)
    return await call_next(request)
