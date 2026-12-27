# Issue #24: Put sources and rules in the tool results and descriptions

## Ajay

## Round 0: implementer

- [for Ajay] Without `data/context.duckdb`, `run_metric_query`, `compile_metric_query` and `get_experiment_results` answer `graph_unavailable`: an answer with no source would break rule 3. `make ask` and `make eval` therefore need `make graph` first, and a run without it ends in `error`.
- [for Ajay] The copilot's instructions replace the platform's instead of adding to them, because the platform's start with `list_metrics`.
- Assumed: `compile_metric_query` gets the name check but no `source`, as it returns no numbers.
- Assumed: an experiment result's metrics are the certified ones that can be split by both `experiment` and `variant`, so that `packages/` names no metric.
- No ADR: the graph-missing and instructions choices are described in `docs/claude-setup.md`.
