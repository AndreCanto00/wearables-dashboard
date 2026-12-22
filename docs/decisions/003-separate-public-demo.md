# 3. A separate project for the public demo

**Status:** in use since 22 December 2026.

## Context

A public website needs no login. The private dashboard holds health data and provider tokens.

## Decision

Run the demo in its own Google Cloud project, with generated data and no access to the private project. Allow at most one website instance. Add a spend cap on Cloud Run and an alert for the whole project.

## Alternatives

- **A second service in the private project:** one wrong permission could expose personal data. A spend cap would also pause the private dashboard.
- **A static site:** cheaper, but it would not show the daily job, stored forecasts, or monitoring.
- **More instances:** not needed at the measured load, and they raise the worst-case cost.

## Consequences

- The forecast job refuses any database without a synthetic marker, as a second barrier.
- Under heavy traffic, visitors wait or see errors. The cap may also pause the site. That is acceptable for a demo.
- Two projects need two sets of settings and alerts.
