# Architecture and data boundaries

```mermaid
flowchart LR
    GC[Garmin Personal API] --> GJ[Garmin job]
    WA[WHOOP API v2] --> WJ[WHOOP job]
    GJ --> FS[(Private Firestore)]
    WJ --> FS
    FS --> WEB[FastAPI + React, private access]
    CSV[Historical WHOOP export] --> R[Import and reconciliation]
    R --> FS
    FIX[Synthetic fixtures] --> DB[(Demo DuckDB)] --> API[Demo FastAPI + React]
    DB --> BM[Template benchmark / local Ollama]
```

## Data model and invariants

- **One source per metric.** Garmin determines running distance; WHOOP determines gym time, sleep, and recovery. The weekly timeline shows every non-running WHOOP activity; the gym metric includes weightlifting and bodybuilding only. The WHOOP device view lists all source workouts. The public and private weekly view also shows six absolute-value trend charts from the same coverage-aware metrics. A run recorded by both contributes once to the combined running total.
- **Stable identity.** WHOOP and Garmin API IDs drive cloud upserts. A replay can update mutable fields without creating another copy of the same ID. The historical CSV uses composite keys only for manual import and display of reconciled times.
- **Time and provenance.** UTC instants and WHOOP offsets are stored separately. Sleep belongs to the local wake-up day. CSV reconciliation found one-hour differences tied to observed offsets, including daylight saving transitions and travel across time zones; the API sync applies no blanket one-hour correction.
- **Atomic publication.** Jobs validate pagination, schema, IDs, size, and checksum before publication. Snapshot, cursor, and active pointer change together; a failure leaves the previous version readable. An ID missing from a replay window is not deleted.
- **Data separation.** The demo generates fictional records in DuckDB. The AI benchmark receives only facts derived from fixtures. Personal snapshots, OAuth credentials, accounts, and cloud permissions stay outside the repository and CI.

## Code map

| Area | Main modules |
| --- | --- |
| Local imports and metrics | `backend/import_whoop.py`, `backend/import_garmin.py`, `backend/weekly.py`, `backend/devices.py` |
| API and dashboard | `backend/api.py`, `frontend/src/` |
| WHOOP API identity and snapshots | `backend/whoop_api_identity.py`, `backend/whoop_api_window.py`, `backend/whoop_api_snapshot.py` |
| Cloud sync and private reads | `backend/cloud_sync_garmin.py`, `backend/cloud_sync_whoop.py`, `backend/cloud_web.py` |
| Demo and benchmark | `portfolio_demo/synthetic_dashboard.py`, `portfolio_demo/fixtures.py`, `portfolio_demo/reports.py` |

Cloud code is included to show implementation decisions and synthetic tests. Personal deployment and its Terraform configuration are excluded from this public copy. Run the [local demo](README.md#run-the-dashboard-without-an-account-or-credentials) for a reproducible path without external providers.
