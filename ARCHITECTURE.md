# Architecture and data boundaries

```mermaid
flowchart LR
    GC[Garmin Personal API] --> GJ[Garmin job]
    WA[WHOOP API v2] --> WJ[WHOOP job]
    GJ --> FS[(Private Firestore)]
    WJ --> FS
    FS --> WEB[FastAPI + React, private access]
    FIX[Synthetic API responses] --> DB[(Demo DuckDB)] --> API[Demo FastAPI + React]
    DB --> BM[Template benchmark / local Ollama]
    LS[LifeSnaps public dataset] --> ML[Offline training] --> MF[Checked model file]
    MF --> DJ[Daily demo job]
    GEN[Generated history] --> DJ --> BK[(Demo bucket)] --> DW[Public demo website]
```

## Data model and invariants

- **One source per metric.** Garmin determines running distance; WHOOP determines gym time, sleep, and recovery. The weekly timeline shows every non-running WHOOP activity, plus WHOOP runs on days without a Garmin run; the gym metric includes weightlifting and bodybuilding only. The WHOOP device view lists all source workouts. The public and private weekly view also shows six absolute-value trend charts from the same coverage-aware metrics. A run recorded by both contributes once to the combined running total.
- **Stable identity.** WHOOP and Garmin API IDs drive cloud upserts. A replay can update mutable fields without creating another copy of the same ID. WHOOP CSV export is no longer supported.
- **Time and provenance.** UTC instants and WHOOP offsets are stored separately. Sleep belongs to the local wake-up day. UTC instants are displayed in `Europe/Rome`, or in another zone during periods listed in the private `WEARABLES_TRAVEL` setting. The API offset is stored but not used for display, because part of the verified history reports it one hour behind the local clock.
- **Coverage.** Garmin coverage ends the day before the last successful sync cursor, so a synced week without runs is a true zero. A week with neither a WHOOP night nor a workout is missing and does not enter a baseline.
- **Rollback.** Each publication records the snapshot it replaced. Rollback restores it, resumes from its cursor, and raises the version so an older running sync cannot publish.
- **Atomic publication.** Jobs validate pagination, schema, IDs, size, and checksum before publication. Snapshot, cursor, and active pointer change together; a failure leaves the previous version readable. An ID missing from a replay window is not deleted.
- **Data separation.** The demo generates fictional records in DuckDB. The AI benchmark receives only facts derived from fixtures. Personal snapshots, OAuth credentials, accounts, and cloud permissions stay outside the repository and CI.

## Code map

| Area | Main modules |
| --- | --- |
| Read model and metrics | `backend/read_model.py`, `backend/whoop_api_projection.py`, `backend/import_garmin.py`, `backend/weekly.py`, `backend/garmin.py`, `backend/devices.py` |
| API and dashboard | `backend/api.py`, `frontend/src/` |
| WHOOP API identity and snapshots | `backend/whoop_api_identity.py`, `backend/whoop_api_window.py`, `backend/whoop_api_snapshot.py` |
| Cloud sync and private reads | `backend/cloud_sync_garmin.py`, `backend/cloud_sync_whoop.py`, `backend/cloud_rollback_whoop.py`, `backend/cloud_web.py` |
| HRV model | `ml/`, `backend/forecast.py`, `backend/forecast_store.py`, `backend/forecast_job.py` |
| Assistant (offline) | `assistant/` |
| Hosted demo | `portfolio_demo/hosted_data.py`, `portfolio_demo/hosted_job.py`, `portfolio_demo/hosted_web.py`, `infra/demo/` |
| Local demo and benchmark | `portfolio_demo/synthetic_dashboard.py`, `portfolio_demo/fixtures.py`, `portfolio_demo/reports.py` |

Cloud code is included to show implementation decisions and synthetic tests. The Terraform for the public demo is in `infra/demo/`. Personal deployment and its Terraform configuration are excluded from this public copy. Run the [local demo](README.md#run-the-dashboard-without-an-account-or-credentials) for a reproducible path without external providers.
