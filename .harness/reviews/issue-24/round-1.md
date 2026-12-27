# Review: issue #24, round 1

Reviewed `c7b62bcfe292baaf8c080b582f470cfd732b38b4`: only what #82 adds on top of #79.

## Verdict

**Passed, 0 must-fix. Not an approval yet: that waits for Ajay's OK.** No query I tried got a number for an uncertified metric, and every result with numbers had the right `source`. One suggestion on the wording of a rule. The differences from the issue that the PR lists are good choices.

## Change map

| File | What it does now |
|---|---|
| `packages/copilot/server.py` | Its own instructions, a line per tool description, the check of metric names, `source` |
| `packages/copilot/context.py` | `certified_metrics()`: names, tables and dimensions from the graph |
| `packages/evals/agent.py`, `Makefile` | A run without a graph is an error, not a wrong answer. `make ask` and `make eval` build it first |
| Tests | The refusals, the sources, no graph, and what may differ from the platform's server |
| Docs, ADR-0028 | The rules and what carries them |

## Flow

```mermaid
flowchart TD
  C[tool call] --> K{query or numbers?}
  K -->|no| P[platform]
  K -->|yes| G{graph there? new}
  G -->|no| E[graph_unavailable]
  G -->|yes| N{all metrics certified? new}
  N -->|no| U["unknown_metric + closest names"]
  N -->|yes| P
  P -->|error| X[passed on as it is]
  P -->|numbers| S["source added first (new)"]
  P -->|empty search| M["don't calculate it yourself (new)"]
```

## Tests

| File | Passed |
|---|---|
| `tests/test_copilot.py` | 4 |
| `tests/test_recording.py` | 15 |
| `tests/test_run.py` | 56 |
| `test_context_lake.py` | 13 |
| `test_copilot_lake.py` | 13 |
| `test_run_lake.py` | 2 |

103 passed, 0 failed, 0 skipped. `ruff check` passes and CI is green. I didn't run the full `make test` myself.

## What I ran

24 calls to the real server on the connected lake.

| Call | Answer |
|---|---|
| `net_revenue`, November 2026 | 127956.06, `source`: `net_revenue`, `core_metrics.daily_revenue` |
| `net_revenue` + `experiment_visitors` | both metrics and both tables in `source` |
| No rows in the period; cut off at `limit: 2` | `source` is there, and `truncated: true` for the second |
| `mrr`, `NR`, `NET_REVENUE` | `unknown_metric`; the last two get `closest: ["net_revenue"]` |
| `order_by: ["mrr"]`; `Metric('mrr', ...)` in `where` | reaches the platform, which refuses it: `invalid_query`, no number |
| `metrics` as a string, a string holding a list, missing, or empty | `invalid_query` |
| Experiment results, also for a period without visitors | the 4 experiment metrics, `core_metrics.experiment_visitors` |
| Unknown experiment, bad date | the platform's error as it is, no `source` |

**Evals:** grading reads the results by key, so `source` changes nothing there. `test_run_lake.py` runs the recording and grading on the copilot's real results and passes. `source` comes first, so a preview of a result that is too long still shows it.

## Acceptance criteria

| Criterion | Evidence |
|---|---|
| `source` of `net_revenue` and of the experiment results | ✅ `test_copilot_lake.py::test_the_copilot_adds_its_rules_and_the_source_to_the_platform_server` |
| `mrr` never reaches the platform, and a mixed query is refused whole | ✅ `::test_a_query_beyond_the_certified_metrics_is_refused_whole` |
| Each rule is named in the PR with what carries it | ✅ PR description |

## Findings

- **[suggestion]** `packages/copilot/server.py:61`: "also not from other metrics" can be read as forbidding a change, a difference or a share, which business users ask for all the time.

## Not checked

The full `make test`, and how a real Claude follows the instructions (#27).
