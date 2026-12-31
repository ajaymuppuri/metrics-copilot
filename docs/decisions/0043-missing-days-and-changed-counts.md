# ADR-0043: Warn about missing days and changed counts, and answer ARR without opening its table

- **Status:** Accepted
- **Date:** 2026-12-31

## Context

The history from July has rows that never arrived, and page views that are counted differently from one day on ([ADR-0042](0042-history-from-july-with-messy-data.md)). metrics-platform's own checks pass or only warn, and [ADR-0036](0036-checks-on-results.md) doesn't notice a missing day in the middle. So Claude could explain a fall that isn't one.

metrics-platform also certifies annual recurring revenue (ARR) now, for Sales. It reads a table with single subscriptions.

## Decision

Two more `warnings`, for `run_metric_query`, `compare_periods` and `run_sql`:

| Code | When |
|---|---|
| `days_missing` | A kind of row that comes nearly every day has none for three or more days in a row, and never otherwise for as long. In total, and for each business unit. Only if the days asked about touch the gap |
| `counting_changed` | The days asked about lie before and after a day from which the metric counts something else. In a comparison, the usual weeks belong to them |

- **What to look at is in `source.yaml`.** `daily_rows` has the four kinds that come nearly every day: one-off purchases, invoice lines, clicks and page views. Refunds, credits and chargebacks often have a week without one. `counting_changes` has the day and what changed, as metrics-platform's change log says it.
- **The code finds gaps itself, and is told about changed counts.** A gap shows in the days. A new way of counting is only a sentence in the change log.
- **It warns, and doesn't hold the number back.** The number is right for the days that are there. If the days can't be read, the number comes with `days_not_checked`.

**ARR is answered like every certified metric, but its table stays closed to SQL.** `metric_tables` in `source.yaml` lists tables that the graph describes and `run_sql` doesn't read. ARR leaves the glossary's list of uncertified names. MRR stays on it: ARR divided by 12 is a number of Claude's own.

**The grader reads one query for several periods.** ARR's natural query for a change is one by month, as `compare_periods` refuses a level. So a result by day, week, month, quarter or year counts by the rows inside the reference's period, added up where there are several. For a level, a month also stands for its last day.

## Alternatives considered

- **Let Claude find the gaps.** It would have to ask by day each time, and it sees only the result it asked for.
- **Any three days without a row.** Acme India, with few purchases, has that by chance.
- **A statistical limit for each kind.** It could tell two gaps from chance, but nobody could check it in their head.
- **Read the changed counts from the change log's text.** A wording could be missed or misread.
- **Open ARR's table to SQL.** It would let Claude count customers or work out churn, which nobody has defined.

## Consequences

- **Two gaps of three days in the same kind silence each other,** and so does a unit that often has none. Then only the days themselves show it.
- `run_sql` gives its period in the query's text. It is known only where the text compares the day itself with dates. Otherwise, such as with `date_trunc`, the warnings come as if every day was asked about. They also come when the query reads another kind of row of the table.
- Whoever changes how a metric is counted has to add it to `counting_changes`.
- An answer takes up to half a second longer.
