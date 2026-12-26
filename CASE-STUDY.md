# Case study: training and recovery dashboard

**[Live demo](https://wearables-demo-pajm64kjjq-ew.a.run.app)** with generated data · [Architecture](ARCHITECTURE.md) · [Model card](ml/MODEL-CARD.md)

## Problem

I train with a Garmin watch and a WHOOP strap. I want to see how sleep and recovery change when training load changes, without rebuilding each week by hand. The hard part is trust: two providers, missing nights, time zones, and values that providers correct later.

## What I built

- **A private dashboard** with daily syncs from both APIs, behind a Google login.
- **A public demo** with generated data and a daily forecast job, in a separate project.
- **A next-night HRV model** trained on LifeSnaps, a public research dataset. No personal data was used.

## Results

| Question | Evidence |
| --- | --- |
| Is the data consistent? | Removing the CSV source changed none of the health values in 455 cycles, 458 sleeps, and 430 workouts |
| Does the model help? | Error 7.11 ms against 7.42 ms for a 7-day mean on later dates, and 7.06 against 7.39 on unseen people |
| Is that more than noise? | Yes: gains of 0.30 ms [0.17, 0.45] and 0.33 ms [0.16, 0.50], resampling people |
| Is its 80% range right for each person? | One width held 94% of nights for low-HRV people and 68% for high-HRV people. A personal range held 80% for both, on unseen people. It is not served yet |
| Does the demo handle load? | About 80 to 100 requests per second and no errors with up to 40 simultaneous users, on a local container |
| Does the assistant answer correctly? | 37 of 40 unseen questions, with no invented numbers. On my own 132 questions, an earlier version got all of them |
| Are failures noticed? | A deliberate job failure sent an email about two minutes after it was recorded |
| Is the code checked? | 200 Python and 18 frontend tests, lint, types, and a model release gate in CI |

## Three decisions

1. [One API source with versioned snapshots](docs/decisions/001-api-snapshots.md)
2. [A small model with a fallback](docs/decisions/002-small-model-with-fallback.md)
3. [A separate project for the public demo](docs/decisions/003-separate-public-demo.md)

## What I learned

### A small gain can still be the right result

Sleep and activity were plausible signals for the forecast. They did not add anything reliable, so the served model uses HRV history only. It also does not foresee bad nights: on the largest drops, the error of the full model was still 24 ms.

### Missing is not zero

An early version counted a week without WHOOP records as zero gym time. Another hid runs recorded only by WHOOP. Each error now has a test that fails if it returns.

### Cold start

The private service stops when idle, and the next visit waited about 15 s. Durations logged during a real cold start showed where the time went:

| Step | Before | After the fixes |
| --- | --- | --- |
| Start the container | 4.8 s | 4.0 s |
| Load the Firestore library | 3.7 s | 2.5 s |
| Read the snapshots | 0.2 s | 0.2 s |
| Build the DuckDB file | 6.3 s | 0.5 s |
| Whole wait, until the data arrived | about 15 s | about 8 s |

My first guess, slow data reads, was wrong. Two causes appeared:

- **DuckDB searched for pandas twice for every value inserted.** The library is not in the image, so thousands of values meant thousands of failed searches. Each table now goes in as one JSON value. In a local container the build fell from 1.3 s to 0.05 s, with identical data.
- **The base image has no compiled standard library.** Python compiled it again at every start. The image now contains compiled files, and loading the application fell from 0.73 s to 0.42 s locally.

An early comparison suggested another fix, but it only measured a slow first run. Alternating both versions exposed the mistake.

The last column is one real visit in the cloud after both fixes. The large drop in the build step is clear, but one visit cannot separate small differences from chance.

### Overlapping runs happen

On the first day of the demo, two job runs overlapped. The storage check refused the second write, the retry succeeded, and the issued forecast stayed unchanged.

## Load test

Local container limited to one CPU and 512 MB, as deployed. Eight seconds per step, with the requests of a normal visit. The computer emulated the cloud processor type, so cloud figures will differ.

| Simultaneous users | Requests per second | Median | 95th percentile | Errors |
| --- | --- | --- | --- | --- |
| 1 | 67 | 18 ms | 21 ms | 0 |
| 5 | 100 | 47 ms | 90 ms | 0 |
| 20 | 79 | 225 ms | 623 ms | 0 |
| 40 | 79 | 439 ms | 1,320 ms | 0 |

Reproduce it with `python infra/demo/load_test.py http://127.0.0.1:8000`. The script refuses addresses that are not local.

## Training assistant

A language model answers questions about the records by choosing among six read-only functions. Code computes every number and blocks answers with numbers that the functions did not return.

On 132 synthetic test questions that I wrote, Gemini 3.5 Flash-Lite answered or refused all of them correctly. Fixed keyword rules managed 106 and showed 6 wrong numbers. That version took about 1.2 s and cost about $0.72 per 1,000 questions; the current one takes about 1.8 s and costs about $1.45. The difference comes mostly from free wording: 20 of 20 against 0 of 20.

The score misses errors of meaning. Seven questions from a user exposed three failures that my 132 had not, including a value per night reported as a value per week. After fixing these, I tested the new version once on 40 questions written by a separate model that knew only the topics. It answered 31 correctly. Most misses needed functions that did not exist, such as finding the best day of a month. With one new function, the next version answered 37 of 40 other unseen questions. The remaining misses use real numbers for the wrong night, quantity, or trend. The [assistant page](assistant/README.md) explains the method and its limits. An [earlier experiment](portfolio/index.html) used a local model to choose report headlines; a fixed template stayed the default there.

## Limits

- The dashboard has one user. Nothing here shows that it would work for many.
- Demo errors describe generated data, not real accuracy.
- The model was trained on Fitbit data. It may not transfer to WHOOP.
- An alert is sent when a job fails or the scheduler reports an error. A trigger that silently never fires is not detected.
- Access with a second, unauthorized Google account has not been tested.
- Actual monthly cloud costs are not recorded yet.
- One historical workout from the API is still unclassified.
