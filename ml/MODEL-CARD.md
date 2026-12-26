# Model card: next-night HRV

**Question.** Can data known this evening predict tonight's heart rate variability (HRV, RMSSD in ms) better than a person's 7-day mean?

**Answer.** Yes, slightly. Ridge regression lowers the average error by about 5% on later dates and 4% on unseen people. The gain comes from recent and long-term HRV history. Sleep, steps, activity, and resting heart rate add no reliable improvement.

## Results

Mean absolute error in ms. Brackets show a 95% interval for the difference from the 7-day mean, resampling people.

| Method | Later dates (1,693 nights, 39 people) | Unseen people (2,219 nights, 42 people) |
| --- | --- | --- |
| Last value | 8.22 | 8.41 |
| 7-day mean (primary baseline) | 7.42 | 7.39 |
| All past mean | 7.52 | 7.52 |
| **Ridge** | **7.04** (−0.37 [−0.51, −0.24]) | **7.09** (−0.30 [−0.45, −0.14]) |
| Gradient boosting | 7.22 (−0.19 [−0.34, −0.02]) | 7.17 (−0.22 [−0.34, −0.10]) |
| Ridge, HRV history only* | 7.11 | 7.06 |

*Follow-up check added after seeing the first results. Adding all other signals changes its error by −0.07 [−0.13, 0.00] on later dates and +0.03 [−0.05, +0.12] on unseen people. The simpler model is therefore the one served. It beats the 7-day mean by 0.30 ms [0.17, 0.45] on later dates and 0.33 ms [0.16, 0.50] on unseen people.

Ranges built to contain 80% of nights contained 82% on later dates and 80% on unseen people. They are wide: about ±11 ms.

## A range that fits the person

One width for everyone gives a correct total and wrong ranges for most people: it held 94% of nights for people with low HRV and 68% for people with high HRV. A second experiment compared five ways to size the 80% range around the same forecast, on unseen people (2,219 nights, 42 people). The interval score adds the width and ten times any miss, so lower is better.

| Range | Interval score | Versus fixed width | Coverage by usual HRV: low / middle / high | People covered 70% to 90% |
| --- | --- | --- | --- | --- |
| Fixed width | 37.9 | | 94% / 77% / 68% | 8 of 36 |
| Scaled by the 7-day mean | 35.7 | −2.2 [−4.7, +0.4] | 82% / 74% / 86% | 17 of 36 |
| Own errors after 28 nights | 34.4 | −3.5 [−5.9, −1.3] | 88% / 82% / 75% | 23 of 36 |
| Quantile model (gradient boosting) | 33.0 | −4.9 [−8.1, −2.2] | 84% / 80% / 80% | 25 of 36 |
| **Scaled and personal** | **32.3** | −5.6 [−8.7, −3.0] | 80% / 77% / 80% | 29 of 36 |

- **The best method** divides each error by the 7-day mean, then mixes the person's own earlier errors with those of other people, who count as 7 or 14 nights. Its mean width is about the same as before (21.6 against 21.3 ms). It puts the width where it is needed.
- **A new user needs about a week.** On the same 1,177 later nights, using only the person's latest 3, 7, 14 or 28 errors gave scores of 33.6, 32.7, 32.4 and 32.3, against 35.6 with none.
- **Order of work.** The measure and the selection rule were committed before the comparison ran. The idea itself came from the error analysis below, on the same dataset, so another dataset should confirm it.
- **Not shown.** The rule compares each method with the fixed width only. The small lead over the quantile model was not tested. The last column counts people with at least 28 nights.
- **Serving.** The public demo uses this range, from [hrv_range.json](../backend/models/hrv_range.json): 200 quantiles of other people's errors and the number of nights that they count for. Run on the same unseen people, the served code gave the same score and coverage after rounding (32.3 and 79%). Forecasts issued before the change keep their old width. If the file fails its checks, the fixed width is used and the job logs a warning. The private dashboard still uses the owner's errors after 28 nights.

`python -m ml.ranges --data daily.csv` rewrites [ranges.json](ranges.json) and the served file.

## Where it fails

- **Unusual nights.** On the largest drops, the error is 24.1 ms, against 26.2 ms for the baseline. The model does not foresee bad nights.
- **High-HRV people.** The error is 10.4 ms, against 4.2 ms for people with low HRV, and the range has the same width for everyone.

## Method

- **Data:** [LifeSnaps](https://doi.org/10.5281/zenodo.7229547), version 4, CC BY 4.0. 71 people wore a Fitbit Sense; 42 have enough HRV history. The dataset is not redistributed here.
- **Target:** measured HRV, when at least 3 of the previous 7 nights have a value.
- **Leakage:** features use rows up to the previous day only. A test changes all later values and checks that features stay identical.
- **Later dates:** seven consecutive test periods of four weeks, each trained on earlier nights only.
- **Unseen people:** five folds with no person in both train and test.
- **Tuning and ranges:** chosen inside the training data only.
- **Selection rule, set in advance:** use a model only if its whole interval beats the 7-day mean.

## Serving

`python -m ml.export` trains the HRV-history ridge on all eligible nights and writes [hrv_ridge.json](../backend/models/hrv_ridge.json): coefficients, training data checksum, and evaluation errors in one file. The first 12 characters of its checksum are the model version. Serving uses plain Python, and tests check that it gives the same result as scikit-learn.

- **Fallback to the 7-day mean:** damaged model file, HRV outside the training range, unusable output, or a recent error more than 10% above the mean's.
- **Monitoring:** missing nights, a shift from the person's own earlier level, recent errors, and how often the range contains the measured value.
- **Release gate:** CI fails if the served file does not match the published evaluation, if its gain is within noise, or if its 80% range covers less than 75% or more than 87% of nights. CI checks the committed results and does not retrain.
- **Thresholds** are engineering choices. They were not tuned on data.
- **Two uses:** the public demo stores each forecast before the night is known. The private dashboard recalculates recent forecasts from earlier nights at start-up. Its range uses the owner's own errors over the last 56 nights, because the width learned from other people may not fit one person.
- **Synthetic data in the demo:** the forecast job refuses a database without the synthetic marker. Demo errors describe generated data and say nothing about real accuracy.

## Limits

- This is not medical advice, and associations here are not causes.
- The study is small and measured by one device. Results may not transfer to WHOOP, whose HRV method and Recovery score differ. No WHOOP or Garmin data was used for training or for the results above. The private dashboard shows how the model does for its owner, and those numbers stay private.
- HRV is missing on many nights, and probably not at random.

## Reproduce

Download `rais_anonymized.zip` from Zenodo and extract `daily_fitbit_sema_df_unprocessed.csv`. The command checks the file's checksum and rewrites [results.json](results.json).

```sh
OMP_NUM_THREADS=1 uv run --locked --extra ml python -m ml.train --data /path/to/daily_fitbit_sema_df_unprocessed.csv
```
