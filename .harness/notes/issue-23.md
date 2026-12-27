# Issue #23: get_context tool (Phase 1 5/9)

## Ajay

## Round 0: implementer

- What Claude gets of a decision record: only the lines that mention the matched metric (ADR-0028).
- Time dimensions are not matched, so the result never shows `revenue__event_date`: a query takes `metric_time`.
- "A metric's table" is reached through its inputs and measures, as `net_revenue` has no measure of its own.
- Rank: metric name, synonym and term come before a label, an `also` word and a dimension's short name ("plan tier"). `truncated` is left out when false, and is true when matches are cut to 5 too.
- `get_context` is answered by the copilot itself, so it works while the platform's server is down.
- [for Ajay] A question that names a dimension but no metric ("churn by region") gets the dimension, without the list of certified metrics or the "nothing covers this" message.
- [for Ajay] Not tried with a real model, in Claude Desktop or on macOS. No eval run (#27); `make eval` needs `make graph` first, or `get_context` answers with an error.
