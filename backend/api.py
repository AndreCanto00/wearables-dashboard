from datetime import date
import os
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException, Query
from fastapi.staticfiles import StaticFiles

from .garmin import add_running_comparisons, add_running_detail
from .devices import device_records
from .storage import connect, database_path
from .weekly import current_day, monday, recent_comparison, weekly_report, weeks

app = FastAPI(title="Training and Recovery Dashboard")


def cloud_project():
    return os.environ["WEARABLES_GCP_PROJECT"]


@app.get("/api/weeks")
def get_weeks():
    if not database_path().is_file():
        return {"weeks": [], "default_week": None, "comparison": []}
    with connect(read_only=True) as connection:
        today = current_day()
        result = weeks(connection, today)
        weekly = recent_comparison(connection, result["weeks"], today)
        return {**result, "comparison": add_running_comparisons(connection, weekly, today)}


@app.get("/api/weeks/{start}")
def get_week(start: date):
    if start != monday(start):
        raise HTTPException(status_code=422, detail="Select the Monday of the week.")
    if not database_path().is_file():
        raise HTTPException(status_code=404, detail="Import WHOOP CSVs to get started.")
    with connect(read_only=True) as connection:
        today = current_day()
        choices = weeks(connection, today)["weeks"]
        if not any(choice["start"] == start for choice in choices):
            raise HTTPException(status_code=404, detail="Week outside the imported range.")
        return add_running_detail(connection, weekly_report(connection, start, today), today)


@app.get("/api/devices/{view}")
def get_device_records(
    view: Literal["garmin", "whoop_sleep", "whoop_recovery", "whoop_activities"],
    limit: int = Query(25, ge=1, le=100),
    offset: int = Query(0, ge=0),
    activity: str | None = Query(None, max_length=80),
):
    if not database_path().is_file():
        return {"items": [], "total": 0, "activity_types": []}
    with connect(read_only=True) as connection:
        return device_records(connection, view, limit, offset, activity)


if os.environ.get("WEARABLES_CLOUD") == "1":
    from fastapi import File, Request, UploadFile

    @app.get("/api/source-status")
    def source_status():
        from google.cloud import firestore

        manifest = firestore.Client(project=cloud_project()).collection("wearables").document("manifest").get()
        if not manifest.exists:
            raise HTTPException(status_code=503, detail="Private data temporarily unavailable")
        state = manifest.to_dict()
        return {
            "garmin_status": state.get("garmin_status"),
            "garmin_last_attempt": state.get("garmin_last_attempt"),
            "garmin_last_success": state.get("garmin_last_success"),
            "whoop_imported_at": state.get("whoop_imported_at"),
            "whoop_source": "api" if state.get("whoop_api_active") else "csv",
            "whoop_api_last_success": state.get("whoop_api_candidate_last_success"),
        }

    @app.post("/api/whoop/import")
    async def upload_whoop(
        request: Request,
        physiological_cycles: UploadFile = File(...),
        sleeps: UploadFile = File(...),
        workouts: UploadFile = File(...),
    ):
        from tempfile import TemporaryDirectory

        from google.cloud import firestore
        from .cloud_whoop import FirestoreWhoopStore, encode_batch, parse_batch

        origin = request.headers.get("origin")
        host = request.headers.get("host")
        if not host or origin != f"https://{host}":
            raise HTTPException(status_code=403, detail="Request origin is not authorized")
        length = request.headers.get("content-length", "0")
        if not length.isdecimal() or int(length) > 16 * 1024 * 1024:
            raise HTTPException(status_code=413, detail="WHOOP CSV files are too large")
        uploads = {
            "physiological_cycles.csv": physiological_cycles,
            "sleeps.csv": sleeps,
            "workouts.csv": workouts,
        }
        with TemporaryDirectory(prefix="whoop-import-") as temporary:
            folder = Path(temporary)
            for name, upload in uploads.items():
                content = await upload.read(5 * 1024 * 1024 + 1)
                if len(content) > 5 * 1024 * 1024:
                    raise HTTPException(status_code=413, detail="WHOOP CSV file is too large")
                (folder / name).write_bytes(content)
            try:
                batch = parse_batch(folder)
                compressed, checksum = encode_batch(batch)
            except (OSError, ValueError) as error:
                raise HTTPException(status_code=422, detail=str(error)) from None
        return FirestoreWhoopStore(firestore.Client(project=cloud_project())).publish(compressed, checksum)


frontend = Path(__file__).resolve().parents[1] / "frontend/dist"
if frontend.is_dir():
    app.mount("/", StaticFiles(directory=frontend, html=True), name="dashboard")
