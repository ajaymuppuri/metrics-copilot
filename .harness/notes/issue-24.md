# Issue #24: Put sources and rules in the tool results and descriptions

## Ajay

## Round 0: implementer

- [for Ajay] Without `data/context.duckdb`, `run_metric_query`, `compile_metric_query` and `get_experiment_results` answer `graph_unavailable`: an answer with no source would break rule 3. `make ask` and `make eval` build the graph first (ADR-0028).
- [for Ajay] The copilot's instructions replace the platform's instead of adding to them, because the platform's start with `list_metrics`.
- Assumed: `compile_metric_query` gets the name check but no `source`, as it returns no numbers.
- Assumed: an experiment result's metrics are the certified ones that can be split by both `experiment` and `variant`, so that `packages/` names no metric.
- The graph-missing and instructions choices are ADR-0028.

## Round 1: reviewer

- 24 calls to the real server: no number for an uncertified metric, no wrong or missing `source`.
- An uncertified name in `order_by` or `where` does reach the platform, which refuses it.
- [for Ajay] "Never calculate a metric ... also not from other metrics" may make Claude refuse "how much did net revenue grow since October?". Suggested one more sentence; #27 will show whether it matters.

## Round 1: fixes

- The rule now says that a change, difference or share of a certified metric is fine.

## Round 2: reviewer

- The suggestion of round 1 is done. The no-match answer of #79 fits the rules: the second call is what brings an unlisted word to `ask_back: true`.

## Round 3: implementer

- The rules table in `docs/claude-setup.md` now also says that a change, difference or share of a certified metric is fine.
- Memory: searched "does Claude ask back when the question says net revenue"; nothing helped.

## Round 3: reviewer

- Passed, 0 must-fix, no findings. The docs row matches the server's text.
