"""Private Cloud Run entry point backed by the active Garmin Firestore snapshot."""

import hashlib
import os
import tempfile
import threading
from pathlib import Path

from fastapi.responses import JSONResponse

from .api import app
from .cloud_whoop import decode_batch
from .snapshot_garmin import decode_rows
from .storage import connect, initialize
from .whoop_api_read_model import materialize_api_snapshot
from .whoop_api_projection import project_api_to_dashboard
from .whoop_api_snapshot import decode_snapshot

PROJECT = os.environ.get("WEARABLES_GCP_PROJECT")
DATABASE = Path("/tmp/wearables-private.duckdb")


def build_database(path, garmin_rows, whoop_batch=None, whoop_api_state=None,
                   *, whoop_api_active=False):
    """Build a complete private read model before replacing the visible file."""
    with connect(path) as database:
        initialize(database)
        if garmin_rows:
            database.executemany(
                "INSERT INTO garmin_activities VALUES (?, ?, ?, ?, ?, ?, ?, ?)", garmin_rows,
            )
        if whoop_api_active and whoop_api_state is None:
            raise ValueError("Snapshot WHOOP API attivo mancante")
        visible_whoop = (project_api_to_dashboard(whoop_api_state, whoop_batch)
                         if whoop_api_active else whoop_batch)
        for kind, rows in (visible_whoop or {}).items():
            if rows:
                placeholders = ", ".join("?" for _ in rows[0])
                database.executemany(f"INSERT INTO whoop_{kind} VALUES ({placeholders})", rows)
        if whoop_api_state is not None:
            materialize_api_snapshot(database, whoop_api_state)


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
                raise ValueError("Manifest Garmin assente")
            state = manifest.to_dict()
            identifier = state.get("garmin_active")
            if not identifier:
                raise ValueError("Snapshot Garmin assente")
            whoop_identifier = state.get("whoop_active")
            api_identifier = state.get("whoop_api_active")
            presentation_csv = (state.get("whoop_api_presentation_csv")
                                if api_identifier else whoop_identifier)
            if api_identifier and not presentation_csv:
                raise ValueError("Riferimento CSV di presentazione WHOOP mancante")
            version = (identifier, presentation_csv, api_identifier)
            if version == self.active and self.path.is_file():
                return
            snapshot = self.client.collection("garmin_snapshots").document(identifier).get()
            if not snapshot.exists:
                raise ValueError("Snapshot Garmin attivo assente")
            data = snapshot.to_dict()
            compressed = data.get("compressed")
            if not isinstance(compressed, bytes) or hashlib.sha256(compressed).hexdigest() != data.get("sha256"):
                raise ValueError("Checksum snapshot Garmin non valido")
            rows = decode_rows(compressed)
            whoop_batch = None
            if presentation_csv:
                whoop = self.client.collection("whoop_snapshots").document(presentation_csv).get()
                if not whoop.exists:
                    raise ValueError("Snapshot WHOOP attivo assente")
                whoop_data = whoop.to_dict()
                whoop_compressed = whoop_data.get("compressed")
                if not isinstance(whoop_compressed, bytes) or hashlib.sha256(whoop_compressed).hexdigest() != whoop_data.get("sha256"):
                    raise ValueError("Checksum snapshot WHOOP non valido")
                whoop_batch = decode_batch(whoop_compressed)
            whoop_api_state = None
            if api_identifier:
                api = self.client.collection("whoop_api_snapshots").document(api_identifier).get()
                if not api.exists:
                    raise ValueError("Snapshot WHOOP API attivo assente")
                api_data = api.to_dict()
                whoop_api_state = decode_snapshot(api_data.get("compressed"), api_data.get("sha256"))
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(prefix=".wearables-", dir=self.path.parent) as folder:
                temporary = Path(folder) / "read-model.duckdb"
                build_database(temporary, rows, whoop_batch, whoop_api_state,
                               whoop_api_active=bool(api_identifier))
                os.chmod(temporary, 0o600)
                os.replace(temporary, self.path)
                os.environ["WEARABLES_DATABASE"] = str(self.path)
                self.active = version


model = None


@app.middleware("http")
async def refresh_private_read_model(request, call_next):
    if request.url.path.startswith("/api/"):
        global model
        if model is None:
            from google.cloud import firestore
            if not PROJECT:
                return JSONResponse({"detail": "Cloud project not configured"}, status_code=503)
            model = CloudReadModel(firestore.Client(project=PROJECT))
        try:
            model.refresh()
        except Exception:
            # Keep source records and credentials out of HTTP responses.
            return JSONResponse({"detail": "Dati privati temporaneamente non disponibili"}, status_code=503)
    return await call_next(request)
