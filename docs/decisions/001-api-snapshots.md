# 1. One API source with versioned snapshots

**Status:** in use since 22 December 2026.

## Context

WHOOP history first came from a CSV export and later also from the API. Two sources meant matching code, two sets of time rules, and an upload form. Data arrives once a day, and a bad sync must not damage what the dashboard shows.

## Decision

The API is the only source. Each sync merges records by API ID and publishes a complete compressed snapshot. The snapshot, cursor, and active pointer change in one Firestore transaction. The previous snapshot stays available for rollback.

## Alternatives

- **Keep the CSV as a fallback:** rejected after a comparison. All 455 cycles, 458 sleeps, and 430 workouts kept identical health values without it.
- **Update one document per record:** a failed sync could leave a mix of old and new data.
- **A managed SQL database:** it adds a fixed monthly cost for one user and about 66 weeks of data.

## Consequences

- A failed sync leaves the last good view in place, and rollback is one command.
- The web service rebuilds a DuckDB file from the snapshot after a cold start. This costs seconds; see the [case study](../../CASE-STUDY.md#cold-start).
- Rewriting everything daily works at this size. It would not suit many users.
