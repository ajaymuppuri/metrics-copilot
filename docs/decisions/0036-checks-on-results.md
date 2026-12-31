# ADR-0036: Every result is checked for what it doesn't cover, and Claude has to say it

- **Status:** Accepted
- **Date:** 2026-12-29

## Context

Ajay asked what happens when metrics-platform has a bug that was missed. The copilot passed its results on as they came. Two kinds of problem hide in that: a result that is right but doesn't cover the question, and a number that is wrong. This decision is about the first.

"Revenue in October" on a lake that starts in November gave an empty value, "the last 30 days" could quietly be 20, and a load that stopped showed only in `data_up_to`, if Claude noticed.

## Decision

Code checks every result of `run_metric_query`, `get_experiment_results` and `run_sql`, and adds `warnings`, each with a code and a sentence. Claude has to say each one that matters for the question.

| Code | When |
|---|---|
| `starts_before_data`, `ends_after_data` | The period asked about reaches beyond the first or last day of a table behind the result, or lies wholly outside it |
| `more_days_than_asked` | Grouped by week, month, quarter or year, the platform adds up whole periods. So 10 to 12 November by month gives all of November. Only if the data has such extra days. The next two then look at the whole periods too |
| `day_not_over` | The data includes today, and so does the period |
| `data_is_old` | The latest day is more days ago than `stale_after_days` in `source.yaml` allows, and the period isn't over before it |
| `nothing_found` | No rows, or only empty values. That can mean zero only for a sum or count, and only for days the data covers |
| `cut_off` | There are more rows than the result shows |

- **It warns, and doesn't hold a number back.** The numbers are right for the days they cover.
- **No metric is calculated again here.** A second calculation belongs in metrics-platform, beside the first (ADR-0017).
- **The limit is per table.** An A/B test that has ended gets no new visitors, so `experiment_visitors` has none.

## Alternatives considered

- **Leave it to Claude,** which already gets `data_up_to`. It has to compare dates itself each time, and doesn't know today's date for sure.
- **Hold the result back.** It would hide a right number, such as this month's so far.
- **One limit for all tables.** Every answer about a finished A/B test would be called old.

## Consequences

- A wrong number still gets through: nothing here can notice it.
- For `run_sql` the period is in the query's text, and for a metric query it can be in `where`. There the period checks don't apply (days given both in `where` and as `start` and `end` can get `more_days_than_asked` without need), and `day_not_over` and `data_is_old` come even when the question is about earlier days only. Claude may then leave them out, as with `cut_off` when somebody asked for the top few.
- A day in the middle that was never loaded isn't noticed. Since [ADR-0043](0043-missing-days-and-changed-counts.md), three in a row are.
- One small query more when a date is given, about a tenth of a second.
- That Claude says the warnings is asked in text only.
