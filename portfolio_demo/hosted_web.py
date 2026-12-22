"""Public read-only demo: the dashboard API over the generated database."""

import json
import os
import tempfile
import threading
import time
from pathlib import Path

from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from backend.api import app

from .bucket import BucketObject

DATABASE = Path(tempfile.gettempdir()) / "hosted-demo.duckdb"
CHECK_SECONDS = 60
HEADERS = {
    "Content-Security-Policy": "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
                               "frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
}


class DemoDatabase:
    def __init__(self, store, path=DATABASE, clock=time.monotonic):
        self.store, self.path, self.clock = store, Path(path), clock
        self.active = self.checked = None
        self.lock = threading.Lock()

    def refresh(self):
        """Fetch a newer database at most once a minute; keep the old one on errors."""
        with self.lock:
            now = self.clock()
            if self.active and now - self.checked < CHECK_SECONDS:
                return
            try:
                generation = self.store.generation()
                if generation is None:
                    raise ValueError("The demo database does not exist yet")
                if generation != self.active:
                    temporary = self.path.with_suffix(".new")
                    temporary.write_bytes(self.store.read(generation))
                    os.replace(temporary, self.path)
                    os.environ["WEARABLES_DATABASE"] = str(self.path)
                    self.active = generation
            except Exception as error:
                print(json.dumps({"severity": "ERROR", "message": "demo_refresh_failed",
                                  "error": type(error).__name__}), flush=True)
                if not self.active:
                    raise
            self.checked = now


demo = None


def refresh():
    global demo
    if demo is None:
        demo = DemoDatabase(BucketObject(os.environ["DEMO_BUCKET"]))
    demo.refresh()


@app.middleware("http")
async def serve_demo(request, call_next):
    if request.url.path.startswith("/api/"):
        try:
            await run_in_threadpool(refresh)
        except Exception:
            return JSONResponse({"detail": "Demo temporarily unavailable"}, status_code=503, headers=HEADERS)
    response = await call_next(request)
    response.headers.update(HEADERS)
    return response
