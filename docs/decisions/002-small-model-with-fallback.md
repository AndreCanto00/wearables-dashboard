# 2. A small model with a fallback

**Status:** in use on the public demo and the private dashboard.

## Context

The demo forecasts the next night's HRV. The [evaluation](../../ml/MODEL-CARD.md) compared simple baselines, ridge regression, and gradient boosting on later dates and on unseen people.

## Decision

Serve ridge regression with HRV history only. Store its coefficients in a checked JSON file and compute the forecast in plain Python. Fall back to the 7-day mean when the file, input, output, or recent error is not acceptable.

## Alternatives

- **Gradient boosting:** its error was higher than ridge in both tests.
- **Ridge with sleep and activity:** no reliable gain, and seven signals to monitor instead of one.
- **A pickled scikit-learn model:** loading it can execute code, and it ties serving to a library version.
- **Only the 7-day mean:** simpler and nearly as good. It remains the fallback.

## Consequences

- The gain is real but small: 0.30 ms and 0.33 ms, about 4%.
- Tests must prove that the Python code matches scikit-learn.
- The private dashboard only runs the finished model; it never trains on personal data. It keeps no stored forecasts, so it recalculates recent ones from earlier nights and says so.
- The forecast does not foresee unusually bad nights, and the interface says so.
