# ADR-0032: Every result with numbers comes with its metrics' definitions

- **Status:** Accepted
- **Date:** 2026-12-28

## Context

In the Phase 1 eval run, one answer said that 4 chargebacks were opened in November, and not that they count on the date of the card payment. Claude had never read the definition: `get_context` knows metrics by name and synonym only, "chargebacks were opened" is neither, and Claude went from the list of names straight to the query. In another eval Claude had read that the amounts are in EUR and said so, but not that there is no amount in the dollars it was asked about.

## Decision

- A result of `run_metric_query` or `get_experiment_results` has `definitions`: the platform's description of each metric in it, from the graph.
- The instructions and the two tools' descriptions ask Claude to compare them with the question's words, to give the number anyway, and to say the difference: the date something counts on, the currency, or what is left out. If the question names a currency the metric isn't in, Claude also says that there is no amount in that currency.

## Alternatives considered

- **Ask Claude to call `describe_metric` before every query.** One more call for each metric, with all its dimensions and measures, also when `get_context` gave the description.
- **Give the descriptions in `get_context` when nothing matches.** That is every metric's each time, and most aren't used.
- **Match "chargebacks were opened" to the metric.** Looser matching would give wrong metrics for other questions, and helps only this kind of question.
- **A note per metric in the glossary.** It would repeat what the platform's definitions already say.

## Consequences

- A result grows by its metrics' descriptions: now up to 256 characters for a metric, and 731 for an experiment's four.
- It depends on the platform's descriptions. If one doesn't say on which date a metric counts, neither does the copilot.
- Whether Claude says the difference is asked in text only. Evals check it with `must_say`.
