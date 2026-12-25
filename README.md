# Training and recovery

A weekly dashboard for Garmin running, WHOOP workouts, sleep, and recovery. Six trend charts show weekly running, gym time, sleep, recovery, HRV, and resting heart rate. This repository contains **code, tests, and synthetic data only**. Personal dashboard data and credentials are private.

**[Live demo](https://wearables-demo-pajm64kjjq-ew.a.run.app)** · [Case study](CASE-STUDY.md) · [Decisions](docs/decisions) · [Interview guide](INTERVIEW.md) · [Architecture](ARCHITECTURE.md) · [HRV model card](ml/MODEL-CARD.md) · [Offline benchmark](portfolio/index.html) · [Per-case results](portfolio/benchmark.json)

Published under the [MIT license](LICENSE).

![Synthetic training dashboard preview](docs/dashboard-preview.png)

## Run the dashboard without an account or credentials

Requires Python 3.12+, [uv](https://docs.astral.sh/uv/), Node 22+, and npm. From this directory:

```sh
uv sync --locked
uv run --locked python -m portfolio_demo.synthetic_dashboard
npm --prefix frontend ci
npm --prefix frontend run build
WEARABLES_DATABASE="$PWD/.demo-dashboard/dashboard.duckdb" \
  uv run --locked uvicorn backend.api:app --host 127.0.0.1 --port 8000
```

Open <http://127.0.0.1:8000>. The generator creates five fictional WHOOP weeks and one fictional Garmin run. The same run also appears among WHOOP activities: the week of **2 February 2026** shows **5 km and one run** in the combined total, while both device views retain their own record. Generated files stay in `.demo-dashboard/`, which Git ignores.

The [HTML benchmark](portfolio/index.html) opens offline and shows 12 previously measured synthetic reports. To **rerun the AI variant**, install local Ollama with `qwen2.5:1.5b`:

```sh
ollama pull qwen2.5:1.5b
uv run --locked python -m portfolio_demo
```

This second command writes to `.demo/`. The dashboard and tests work without Ollama.

## Checks

```sh
uv sync --locked --extra cloud --extra ml --group dev
uv run --no-sync ruff check .
uv run --no-sync mypy backend ml portfolio_demo infra assistant
uv run --no-sync python -m pytest -q
npm --prefix frontend ci
npm --prefix frontend run lint
npm --prefix frontend test
npm --prefix frontend run build
```

The 193 Python and 18 frontend tests use fixtures and simulated clients. GitHub Actions runs these checks and generates the synthetic demo database; it has no secrets or access to personal accounts.
A temporary clean checkout also passed demo generation, frontend build, week detail, and both device views.

## HRV model

[`ml/`](ml/MODEL-CARD.md) predicts the next night's HRV on the public LifeSnaps dataset. Ridge regression beats a 7-day mean by about 5% on later dates and 4% on unseen people. A follow-up check showed that sleep and activity add nothing reliable beyond HRV history.

The synthetic demo serves the simpler HRV-history model. The generator replays past nights in order: each forecast uses only earlier nights, is stored once, and is then checked against the generated value. If data is missing, the model file is damaged, the input is unusual, or recent errors are high, the demo shows the 7-day mean instead. A dashboard without issued forecasts shows only the 7-day mean.

```sh
uv run --locked python -m backend.forecast_job --db .demo-dashboard/dashboard.duckdb
```

The [live demo](https://wearables-demo-pajm64kjjq-ew.a.run.app) uses generated data only, and a daily job issues the next forecast. See [how it is hosted](infra/demo/README.md).

## Training assistant

[`assistant/`](assistant/README.md) lets a language model answer questions through six read-only functions, while code checks every number. It answered 37 of 40 unseen questions correctly and refused all 8 that it should refuse. An earlier version got 132 of 132 on the questions that I wrote myself, which shows how optimistic such a test can be. It has a [local page](assistant/README.md#try-it) that shows the functions called and the data used, and it is not on the live demo.

![Assistant page with generated data](docs/assistant-preview.png)

## How it works

- Garmin supplies running distance and duration; WHOOP supplies gym time, sleep, and recovery. The weekly timeline shows WHOOP activities, while the gym metric counts weightlifting and bodybuilding. The WHOOP device view opens on Activities and lists every source workout, including runs.
- Each week is compared with the median of the previous four weeks. Sleep and recovery metrics require at least five measurements; missing data stays distinct from zero.
- WHOOP API v2 is the only WHOOP source. The demo sends fictional API responses through the same normalization and projection as the cloud sync. Cloud code implements versioned snapshots, cursors, upserts by API ID, atomic publication, rollback to the previous snapshot, and serialized token refresh.
- A week without any WHOOP record is missing, not zero. A week without runs is zero only after a Garmin sync has covered it. Runs recorded only by WHOOP appear in the timeline on days without a Garmin run and are never added to distance.
- Real data is unnecessary for the demo and must not enter this repository, logs, or CI.

Personal GCP configuration, credentials, snapshots, and account-specific operating procedures are excluded from this distribution. Cloud entry points require `WEARABLES_GCP_PROJECT`; using another project requires an explicit identity, permissions, secrets, and destination setup.

## Status and limitations

On 20 December 2026, the first scheduled WHOOP sync in the private project completed one task and published a new snapshot version. A replay preserved the aggregate counts. The [case study](CASE-STUDY.md) separates observed aggregate results, synthetic tests, and open items. In particular, one historical WHOOP API workout is still unclassified; the demo contains no personal data.
