# ADR-0028: The copilot's server carries the rules, and gives no number without its graph

- **Status:** Accepted
- **Date:** 2026-12-27

## Context

We don't control Claude's prompt in the app ([ADR-0006](0006-interface-claude-plus-mcp.md)), so the server has to carry the rules: cite the source, never invent a metric, ask back only when the numbers differ. Until now it passed on metrics-platform's instructions, which say to start with `list_metrics`. The certified list and the tables behind each metric come from the graph, a file that has to be built.

## Decision

- The copilot sends its own instructions instead of the platform's, and adds a line to each tool's description.
- It refuses a query that names anything but certified metrics, whole, before the platform sees it.
- Every result with numbers starts with its `source`.
- Without the graph, the tools that query or return numbers answer `graph_unavailable`. `list_metrics` and `describe_metric` still work.
- `make ask` and `make eval` build the graph first, so a run never uses an old one.

## Alternatives considered

- **Add ours to the platform's instructions.** They would tell Claude to start with two different tools.
- **Give numbers without a `source` when the graph is missing.** An answer without a source counts as wrong ([ADR-0022](0022-no-source-fails.md)).
- **Drop the unknown metric and run the rest of the query.** Claude could present half an answer as the whole.

## Consequences

- A change to the platform's instructions no longer reaches Claude; its tool descriptions still do.
- When to ask back stays text only: code can't check it.
