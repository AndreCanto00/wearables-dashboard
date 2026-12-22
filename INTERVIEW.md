# Interview guide

## Two-minute story

I built a private training dashboard that combines Garmin running with WHOOP workouts, sleep, and recovery. The problem was not drawing charts: it was making weekly numbers trustworthy across two providers. I started from local exports, reconciled WHOOP API v2 against that history, then removed the CSV path once the API-only view reproduced every health value. Stable API IDs let a replay update records without duplicating them. The public repository uses fictional data only, but exercises the same import, weekly metrics, and interface code.

The dashboard leads with the week’s largest changes and the HRV forecast, drawn against 28 past nights. Daily charts, twelve-week trends and a day-by-day log follow. Running totals come only from Garmin; other activity types come from WHOOP. Missing measurements remain missing. I also benchmarked a local LLM against a fixed template for choosing a report headline. Both rendered 36/36 numerical facts correctly in 12 synthetic cases; the AI chose the expected headline in 6/12 cases versus 5/12 for the template, while adding far more latency. I kept the template as the default.

I then trained a next-night HRV model on a public research dataset and tested it on later dates and unseen people. A small ridge model beat a 7-day mean by about 4%, beyond noise. Sleep and activity added nothing reliable. It runs on a public demo with generated data, stores each forecast before checking it, and falls back to the mean when something looks wrong.

## Five-minute demo

1. Run the synthetic dashboard using the commands in [README.md](README.md#run-the-dashboard-without-an-account-or-credentials). Open the week of 2 February 2026. Show the six trend charts and the daily timeline.
2. Show that the fictional 5 km run is present in both provider views, but counts once in the Garmin weekly total. Show that WHOOP weight training contributes to gym time.
3. Open [ARCHITECTURE.md](ARCHITECTURE.md). Explain API identity, versioned snapshots, cursor publication, and the private/public data boundary.
4. Open the [live demo](https://wearables-demo-pajm64kjjq-ew.a.run.app) and the forecast card, then the [model card](ml/MODEL-CARD.md). Explain the baseline, the two tests, the range, and the fallback.
5. Open [CASE-STUDY.md](CASE-STUDY.md). Separate synthetic test evidence from private aggregate observations, and show one [decision record](docs/decisions).

## Questions to be ready for

| Question | Evidence and answer |
| --- | --- |
| How do you avoid duplicates? | Garmin and WHOOP API IDs are the upsert keys. Snapshot and cursor publication are atomic; replay updates mutable fields. A duplicate fictional run across providers contributes once to running metrics. |
| How do you handle time zones? | Keep UTC instants and record offsets. Historical CSV/API reconciliation identified one-hour differences linked to offsets, daylight-saving changes, and travel. Display uses `Europe/Rome` with explicit travel periods, never a blanket one-hour correction. |
| What does “no data” mean? | It stays distinct from a measured zero. The weekly view requires enough observations for a comparison; trend charts leave missing points blank. |
| How is personal data protected? | The public demo and CI use synthetic fixtures. The private dashboard uses IAP, scoped service identities, and personal Firestore snapshots. No credentials or health records enter this repository. |
| Did AI help? | On 12 declared synthetic cases, AI gained one expected headline over the fixed template, with much higher latency. This is insufficient to replace the deterministic default; a stronger deterministic editorial baseline is still planned. |
| Why serve such a small gain? | To show the whole path from evaluation to monitoring. The model card states that the gain is about 4% and that bad nights are not foreseen. The 7-day mean would be a defensible choice, and the private dashboard uses it. |
| How do you know there is no leakage? | Features use earlier days only. A test changes all later values and checks that the features stay identical. People and dates are also kept apart between training and test. |
| How good is the assistant? | On my own 132 questions it was perfect, so I did not trust the test. Seven questions from a user exposed three failures. After fixing them, I ran 40 unseen questions once and got 31. The misses showed a missing function. I added it and got 37 on 40 other unseen questions. The sets are small, so part of the gain may be chance. The remaining risk is a real number for the wrong question, which my number check cannot see. |
| What would you improve next? | Measure the cold-start change in the cloud, link weekly values to exact source records, add focused boundary tests, and record actual cloud cost and a Mac-off scheduled run. |

## Before the interview

- Confirm the public CI is green and run the synthetic demo from a clean checkout. Use the private dashboard only if the interview setting permits personal data on screen.
- Rehearse the five-minute path and the two-minute story. Keep one concrete failure and recovery example ready: an injected Garmin sync failure preserved the previous snapshot and cursor, then replay completed without duplicates.
- Keep limitations explicit: one historical WHOOP API workout and one recovery remain unclassified; second-user IAP denial, Mac-off operation, actual costs, and provider-side failures need further evidence.
