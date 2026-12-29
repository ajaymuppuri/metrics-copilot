# ADR-0037: A number is held back when a data check failed for a table behind it

- **Status:** Accepted
- **Date:** 2026-12-29

## Context

Ajay asked what happens when metrics-platform has a bug that was missed. ADR-0036 covers results that are right but incomplete. A wrong number still got through.

metrics-platform now calculates net revenue a second time from the raw rows at every load, and keeps the result of all its data checks in the lake, with the days they cover (its ADR-0012 and ADR-0013). Ajay decided: if a check failed for a number, the copilot doesn't give it and says why.

## Decision

- Before every `run_metric_query`, `get_experiment_results` and `run_sql`, the copilot reads the newest result of each check for the tables behind the number.
- **A failed check on a day asked about: no number.** Claude gets the error `check_failed` with the table, the check and the failed days, and is told to say so and not to get the number another way.
- **No result, or a check that didn't run: the number with the warning `not_checked`.** After a failure, a check that didn't run releases nothing: only a pass does. Without a result, holding back too would mean that the copilot goes silent whenever the recording breaks, or on an older lake.
- **Results that can't be read: no number either.** They may hold a failure. Claude gets the error `checks_unreadable` and tries once more (`run_sql`: its usual error for a lake it can't read). Reading them takes at most 3 seconds.
- **It is per table and day.** By week, month, quarter or year, the platform adds up whole periods, so the copilot looks at all their days. Any failed check on a table holds back all its metrics for the days it covers. A check without days covers all of them, and so does a question without a period. For `run_sql` the period isn't known, so every failed day counts.
- **The copilot only reads the result.** It checks no number itself (ADR-0017). `check_results` in `source.yaml` names the table.

## Alternatives considered

- **Warn, but give the number.** A wrong number with a warning still ends up in a slide.
- **Hold back when there is no result, too.** One missing row would stop every answer.
- **Hold back only the metrics that the check is about.** The platform doesn't say which those are, and a wrong country or missing row is wrong for all of them.

## Consequences

- Only what a check looks at is noticed. The second calculation covers net revenue by day, country and plan, not the other metrics.
- A failed check on one column holds back metrics that don't use it.
- `pass` is from the last tested build. A table built without tests afterwards isn't noticed.
- A check that is renamed or removed while it fails holds the table back for good: another build keeps the old results. metrics-platform's `make lake-reset` deletes the lake with them.
- While the platform loads late rows, a check can fail for a moment. The number comes back with its next run.
- That Claude doesn't get the number another way is asked in text. The other tables are checked on their own.
