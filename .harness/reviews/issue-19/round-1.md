# Issue #19, round 1

Reviewed head: `a87caf2`. The dependency on #18 is waived by Ajay.

**Changes needed: 1 must-fix, 1 suggestion.** The graph is right: every count matches the YAML by hand, and its metric-to-dimension links match metrics-platform's own service. But three of the seven kinds of link can be deleted from the code and every graph test still passes. One extra assertion fixes that.

## Change map

| File | What it does now |
|---|---|
| `packages/copilot/graph.py` | Creates the `nodes` and `edges` tables, checks for broken edges, writes to a temporary file and renames it; `make graph` prints the counts |
| `packages/copilot/ingest/dbt.py` | Turns the two dbt manifests into nodes and edges, tables limited to `source.yaml` |
| `packages/copilot/__init__.py`, `ingest/__init__.py` | Package docstrings |
| `tests/test_graph.py` | A broken edge fails the build and the last graph stays |
| `deployments/metrics-platform/tests/test_graph_lake.py` | The issue's values on the connected checkout |
| `Makefile` | `make graph` |
| `pyproject.toml`, `uv.lock`, `README.md` | `duckdb==1.5.6`, as metrics-platform pins it |
| `AGENTS.md`, `docs/README.md`, `docs/plan.md` | The new folder and command; Phase 1 in progress |

## Flow

All of it is new, except `find`.

```mermaid
flowchart TD
    A[make graph] --> B[evals.platform.find]
    B -->|no checkout, lake or manifest| X1[Exit 1, says what to run]
    B --> C[ingest/dbt.py]
    S[semantic_manifest.json] --> C
    M[manifest.json, tables in source.yaml only] --> C
    C --> D{Every edge end is a node?}
    D -->|no| X2[Exit 1, names the edge; old graph stays]
    D -->|yes| E[Temporary DuckDB file]
    E --> F[Rename to data/context.duckdb]
    F --> G[Print counts by kind]
```

## Tests

| File | Passed | Failed | Skipped |
|---|---|---|---|
| `tests/test_graph.py` | 1 | 0 | 0 |
| `deployments/metrics-platform/tests/test_graph_lake.py` | 5 | 0 | 0 |

`make lint` passes. I didn't repeat the full `make test`: the coordinator reported it passing on this head (339 passed; references 19 passed and 1 rule).

## Acceptance criteria

| Criterion | | Evidence |
|---|---|---|
| `make graph` builds the graph in one command | ✅ | "What I ran": 89 nodes, 216 edges |
| 15 metrics, 16 measures, 3 tables | ✅ | `test_the_metrics_measures_and_tables` |
| `net_revenue` uses its 6 metrics, `chargeback_rate` 2 | ✅ | `test_the_metrics_a_metric_is_made_of` |
| Path from `net_revenue` to `core_metrics.daily_revenue` | ✅ | `test_net_revenue_leads_to_its_table` |
| No `raw` or `base` node | ✅ | `test_there_is_no_raw_or_base_node` (fails when I remove the table filter) |
| Two builds give the same rows | ✅ | `test_two_builds_give_the_same_rows` |
| A broken edge fails the build | ✅ | `test_a_broken_edge_fails_the_build_and_leaves_the_last_graph` |

## What I ran

```text
$ make graph
nodes (89)  column 42, dimension 13, measure 16, metric 15, table 3
edges (216) has_column 42, has_dimension 122, reads_column 13, reads_table 17, uses_measure 12, uses_metric 10

$ METRICS_PLATFORM_DIR=/nope make graph      (exit 1)
No metrics-platform checkout: /nope/.git doesn't exist. Run `make install` and `make lake` in metrics-platform ...
```

By hand, from metrics-platform's YAML at the pin `70671bd`:

| Kind | Working | Total |
|---|---|---|
| metric | 11 revenue + 4 experiment | 15 |
| measure | 13 + 3 | 16 |
| dimension, and its `reads_column` | 10 + 3 | 13 |
| column, and its `has_column` | 17 + 17 + 8 | 42 |
| `has_dimension` | 11 x 10 + 4 x 3 | 122 |
| `reads_table` | 16 measures + `daily_revenue` from `revenue_events` | 17 |
| `uses_measure` | 15 metrics - 3 derived or ratio | 12 |
| `uses_metric` | 6 + 2 + 2 | 10 |

Against metrics-platform's own `list_dimensions()`: 122 pairs on both sides. The only difference is the name of the time dimension: the graph has `revenue__event_date` and `experiment_visitor__first_exposure_date`, the service lists `metric_time__day`. A query grouped by `revenue__event_date` works.

Removing one piece of `ingest/dbt.py` at a time, then running the 6 graph tests:

```text
has_dimension edges          6 passed
has_column edges             6 passed
table reads_table table      6 passed
filter on readable tables    2 failed, 4 passed
```

## Findings

1. **[must-fix]** `deployments/metrics-platform/tests/test_graph_lake.py:46`: `has_dimension`, `has_column` and table `reads_table` table are edges the issue asks for, but no test covers them. I removed each in turn from `ingest/dbt.py` and all 6 graph tests still passed. `has_dimension` is the largest kind (122 of 216) and has the least obvious logic. Fix: assert the edge counts by kind, with the arithmetic in a comment.
2. **[suggestion]** PR description: "Part of #2" should be "Part of #3"; this is Phase 1.

## Not checked

- The full `make test`, not repeated (see Tests).
- Metric kinds and settings metrics-platform doesn't use today: cumulative and conversion metrics, filters on a metric's inputs, dimensions defined by an SQL expression.
