# Case study: Garmin and WHOOP dashboard

## Product question

When training load changes, I want to see how sleep and recovery change without rebuilding every week by hand. The dashboard compares up to eight complete weeks. Each week uses the median of the previous four as a reference; insufficient coverage is never displayed as zero.

## Technical decisions

Garmin supplies running metrics; WHOOP supplies gym time, sleep, and recovery. The demo generates both sources from fixtures: a synthetic **5 km** run appears on both devices but contributes **once** to weekly distance. The project uses DuckDB for local views, FastAPI and React for the interface, and Firestore with versioned snapshots for the private dashboard. Six weekly trend charts show absolute values and leave missing measurements blank. See the [architecture](ARCHITECTURE.md) for boundaries.

The initial WHOOP import came from CSV. Before enabling API v2, reconciliation uniquely matched **449 cycles, 448 recoveries, 452 sleeps, and 426 workouts** from the CSV. For 244 sleeps and 239 workouts with one-hour timestamp differences, start and end moved together, and the CSV offset differed from the API offset by one hour. This comparison prevented duplicate historical records. Three activity names differ between API and CSV even though duration and Strain agree in the matched records. The API then became the only WHOOP source, and the CSV importer, upload form, and matching code were removed.

Before removing them, I compared the CSV-assisted and API-only views on the private snapshots. All **455 cycles, 458 sleeps, and 430 workouts** kept identical health values, and all 66 weeks were retained. Only three nights changed their displayed time: each crossed a daylight-saving transition, where the export had applied one offset to the whole night. One weekly metric changed: a synced week without runs now reads 0 km instead of "no data".

## Observed evidence

| Check | Result | Scope |
| --- | --- | --- |
| Automated tests | **118 Python and 9 frontend passed** | Fixtures and simulated clients; no real account |
| Frontend build | Succeeded with Vite | Public code |
| Two-source demo | UI and API views respond; 5 km, one run in the total | Synthetic data only |
| Clean checkout smoke | Demo generation, frontend build, week detail, and both device views responded | Synthetic data in a temporary checkout |
| First private WHOOP API snapshot | 452 cycles, 451 recoveries, 455 sleeps, 429 workouts | Aggregate counts only |
| First scheduled WHOOP run, 20 December 2026 | One successful task; new active version, unchanged counts | Private cloud; no records or tokens published |

## AI decision

I compared a deterministic template with a variant that uses local Ollama to choose the editorial lead. Code still computes the numbers and renders the facts. Across **12 synthetic scenarios**, both variants reported **36/36 correct numerical facts**. The template chose the expected lead in **5/12** cases, the AI variant in **6/12**; median latency was **0.011 ms** and **273.8 ms**, respectively, in a local run. The template remains the default. The [offline benchmark](portfolio/index.html) and [per-case results](portfolio/benchmark.json) show examples, errors, and method.

## Open limitations

- One historical API workout was absent from the former CSV export and remains unclassified. It is kept as a distinct API record.
- A WHOOP run is hidden on any day that also has a Garmin run, even if they were two different sessions.
- Private access has been tested with the owner account and anonymous requests. A test using a second authenticated but unauthorized user is still missing.
- A cold start can delay the private dashboard. The service scales to zero to avoid an idle instance; a request then reconstructs a local read model from Firestore. Request logs showed about 15 seconds for the first week-list response and under 0.1 seconds for a warm week detail. Actual cloud costs and an operational run while the Mac is off have not yet been recorded. The public demo does not depend on the cloud.
- The AI comparison still needs a deterministic baseline that applies the same editorial rubric, in addition to the already measured fixed-order template.

The public repository contains code and fixtures to reproduce the synthetic checks. Dates, counts, and personal cloud results are shown only in aggregate.
