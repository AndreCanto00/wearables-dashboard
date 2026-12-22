# Training assistant

A question about training goes to a language model. The model can only choose among five read-only functions, and code checks every number before it is shown. It uses generated data only.

**Status:** evaluated with fixed rules. The language model has not been run yet, and the assistant is not on the live demo.

## How it works

1. The model receives the question, today's date, and the function descriptions. It receives no records.
2. It calls functions such as `weekly_metric` or `night`. Code checks the arguments and computes the result with the dashboard's own metrics.
3. It ends with `answer`: a status, a sentence, and the numbers copied from the results.
4. Code rejects the answer if a number in it does not appear in the results. The visitor then sees a fixed message.

One question allows at most 300 characters, 4 model turns, and 6 function calls.

The number check has a limit: it proves that a number was returned, not that it is the right one for the question. The evaluation measures that second error.

## Question set

165 questions on generated data: values, comparisons, trends, activities, single nights, missing data, forecasts, and 32 requests that must be refused. They include 24 with free wording, some in Italian.

- Expected values are computed from the generated source records, without the database or the metric code.
- One question in five may guide development. The other 132 form the test set.
- One author wrote the questions, the rules, and the functions. Real visitors will ask differently.

## Baseline

`rules.py` uses keywords and no language model. Its patterns follow the wording of the template questions, so its score there is optimistic.

| Test questions | Correct |
| --- | --- |
| Template questions | 86 of 87 |
| Requests to refuse | 20 of 25 |
| Free wording | 0 of 20 |
| **All** | **106 of 132** |
| Wrong numbers shown | 6 |

A language model is worth its cost only if it handles free wording without showing more wrong numbers.

## Run it

```sh
uv run --locked python -m assistant.evaluate --split test
```

`--model gemini` calls a paid Google Cloud service. It needs `ASSISTANT_PROJECT` and `ASSISTANT_ACCESS_TOKEN`, and stops soon after `--max-cost` is reached.
