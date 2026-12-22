# Training assistant

A question about training goes to a language model. The model can only choose among five read-only functions, and code checks every number before it is shown. It uses generated data only.

**Status:** evaluated offline. It is not on the live demo.

## How it works

1. The model receives the question, today's date, and the function descriptions. It receives no records.
2. It calls functions such as `weekly_metric` or `night`. Code checks the arguments and computes the result with the dashboard's own metrics.
3. It ends with `answer`: a status, a sentence, and the numbers copied from the results.
4. Code rejects the answer if a number in it does not appear in the results. The model may correct it once. After that, the visitor sees a fixed message.

One question allows at most 300 characters, 4 model turns, and 6 function calls.

The number check has a limit: it proves that a number was returned, not that it is the right one for the question. The evaluation measures that second error.

## Question set

165 questions on generated data: values, comparisons, trends, activities, single nights, missing data, forecasts, and 32 requests that must be refused. They include 24 with free wording, some in Italian.

- Expected values are computed from the generated source records, without the database or the metric code.
- One question in five may guide development. The other 132 form the test set.
- One author wrote the questions, the rules, and the functions. Real visitors will ask differently.

## Results

**On 40 unseen questions, the current version answers 31 correctly.** A separate model wrote them from a list of topics, without seeing the code or other questions. The expected answers were committed before the single run. [`unseen-questions.json`](unseen-questions.json) holds every question, answer, and grade.

| Unseen questions | Correct |
| --- | --- |
| About recorded data | 20 of 28 |
| Vague | 3 of 4 |
| To refuse | 8 of 8 |
| **All** | **31 of 40** |

No answer contained an invented number. Of the nine misses, seven gave no usable answer and two were misleading:

- **Missing functions, six questions.** Nothing finds the best or worst day, counts days below a value, compares two months, or covers all history at once.
- **One total not given.** The model may not add numbers, so it listed four weeks.
- **An unfair comparison.** Two days of this week were compared with a full usual week.
- **A guess.** For "that bad week a while ago", it chose a week without saying that the question was unclear.

One answer that counts as correct still calls a typical value an average. The grades come from one reader. Model-written questions may also differ from what people ask.

### Earlier test on my own questions

These results belong to an earlier version, commit `976a956`.

Test set of 132 questions, run once on 22 December 2026 after the code and settings were frozen. [`results.json`](results.json) holds every answer.

| | Fixed rules | Gemini 3.5 Flash-Lite |
| --- | --- | --- |
| Template questions | 86 of 87 | 87 of 87 |
| Requests to refuse | 20 of 25 | 25 of 25 |
| Free wording | 0 of 20 | 20 of 20 |
| **All** | **106 of 132** | **132 of 132** |
| Wrong numbers shown | 6 | 0 |
| Median time | 0.001 s | 1.2 s |
| 95th percentile | 0.02 s | 1.7 s |
| Cost per 1,000 questions | none | about $0.72 |

The rules use keywords from the template questions, so their score there is optimistic and they fail on other wording.

### How to read a perfect score

- **It is not proof of no errors.** With 132 questions, a true error rate of up to about 2% would still be compatible with this result. For the 20 questions with free wording, the limit is about 14%.
- **The score checks the number, the status, and the function. It does not check the sentence.** Reading the answers showed 3 that call a median an "average". The number is right and the word is wrong.
- **The test is easier than real use.** One author wrote everything, had seen the test questions, and used clean generated data.

### Seven real questions found more

A user then wrote seven questions in Italian. Each ran three times on the tested version, with the expected answer fixed first. Four were fine. Three failed every time:

| Question | Problem |
| --- | --- |
| "Are you increasing your weekly running volume over the last 2 months?" | A correct answer was blocked |
| "Do you recover well, or are you often tired in the morning?" | It gave recovery scores without saying that tiredness is not recorded |
| "How much do you sleep on average in the last few hours?" | It reported about 430 minutes of sleep per week. That is the value per night |

The last one passed the number check, because the number itself was real. The assistant now differs from the tested version:

- Function results state what each number means, such as "median minutes per night".
- Trends include a computed change between the earlier and the recent half.
- Calling a median an "average" is blocked. A blocked answer gets one chance to be corrected.
- Dates and week counts that the model requested may appear in the sentence.

After these changes the seven questions gave correct numbers in all 21 runs. The vague one now names the period it used, but does not always say that the question was unclear. A repeat of the 132 questions gave 130 correct for $0.14. The two misses gave the right sentence but did not list the requested number first, which the score requires. These are regression checks, not new evidence. The 40 unseen questions above measure this version.

### Settings

On the 33 development questions, early runs lost time on the wrong year or week. Naming last week's dates in the instructions fixed this. Three thinking levels then gave equal results, so the cheapest, `LOW`, was used.

## Run it

```sh
uv run --locked python -m assistant.evaluate --split test
```

`--model gemini` calls a paid Google Cloud service. It needs `ASSISTANT_PROJECT` and `ASSISTANT_ACCESS_TOKEN`, and stops soon after `--max-cost` is reached.
