# ADR-0030: Every result with numbers says what day its data goes up to

- **Status:** Accepted
- **Date:** 2026-12-28

## Context

The copilot queries the lake for every question, but the lake is only as recent as its last load. If loading stops, an old number looks like a current one, and "this week" quietly means part of it. Ajay asked for the date in every answer.

## Decision

- A result of `run_metric_query` or `get_experiment_results` has `data_up_to`: for each table behind it the latest day of its metrics (`metric_time`), or null if that can't be read. The instructions and the two tools' descriptions ask Claude to say it in every answer with a number, to say when the period asked about ends later, and never to assume a date.
- For an experiment that is the last day a visitor first saw a test, not the last trial. Claude is told so, and not to call a test unsettled or its data old because of that day alone. The platform's warning that a running test's last 7 days read low still holds.
- The server asks for it with the platform's own `run_metric_query`, over all certified metrics of the table, for each result and before the numbers. It gets 5 seconds, so that with the numbers' 50 it stays under the 60 the evals give the server.

## Alternatives considered

- **One date for the whole lake.** If only the revenue stopped loading, the other tables would hide it.
- **One date per result, of the table that ends first.** It would be wrong for the numbers from the other table.
- **The latest day of the metric asked for.** A metric with no rows on the last days would make the data look older than it is.
- **Read it once when the server starts.** The lake can be loaded again while the app is open.
- **Fail the call when the date can't be read.** The numbers are still right; Claude says that it doesn't know how recent they are.
- **Give it in `get_context` too.** That runs no query, and which tables count is known only once there is a result.

## Consequences

- One small query more per result and table, about a tenth of a second.
- It is the last day that has data, not the time of the last load, and that day may still be incomplete.
- That Claude says the date is asked in text only. No eval checks it, and the Phase 0 baseline doesn't have it, as it runs on the platform's own server.
