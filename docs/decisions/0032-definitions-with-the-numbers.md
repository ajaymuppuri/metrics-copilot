# ADR-0032: Every result with numbers comes with its metrics' definitions

- **Status:** Accepted
- **Date:** 2026-12-28

## Context

In the Phase 1 eval run, two of three answers about the chargebacks opened in November failed. One said 4, and not that they count on the date of the card payment. Claude had never read the definition: `get_context` knows metrics by name and synonym only, "chargebacks were opened" is neither, and Claude went from the list of names straight to the query. The other had read it and explained it, but then said it couldn't give the figure. In another eval Claude had read that the amounts are in EUR and said so, but not that the metric has no figure in the dollars it was asked about.

## Decision

- A result of `run_metric_query` or `get_experiment_results` has `definitions`: the platform's description of each metric in it, from the graph.
- The instructions and the two tools' descriptions ask Claude to compare them with the question's words, and, if the metric fits the question but differs in a detail, to give the number as the answer and say the difference: the date something counts on, the currency, or what is left out. If the question names another currency than an amount is in, Claude also says that the metric has no figure in that currency. The table behind it may have one.
- A metric without a description is left out of `definitions`.

## Alternatives considered

- **Ask Claude to call `describe_metric` before every query.** One more call for each metric, with all its dimensions and measures, also when `get_context` gave the description.
- **Give the descriptions in `get_context` when nothing matches.** That is every metric's each time, and most aren't used.
- **Match "chargebacks were opened" to the metric.** Looser matching would give wrong metrics for other questions, and helps only this kind of question.
- **A note per metric in the glossary.** It would repeat what the platform's definitions already say.

## Consequences

- A result grows by its metrics' descriptions: now up to 256 characters for a metric, and 731 for an experiment's four.
- It depends on the platform's descriptions. If one doesn't say on which date a metric counts, neither does the copilot.
- Whether Claude says the difference is asked in text only. Evals check it with `must_say`.
