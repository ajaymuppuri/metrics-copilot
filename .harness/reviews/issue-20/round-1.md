# Review: issue #20, round 1

Reviewed `d29ae1c5f70ad4d49f58c8fab8055ed2f153ab49`.

## Verdict

**Passed, 0 must-fix. Not an approval yet: that waits for Ajay's OK.**

The 11 decision records are in the graph with their whole "Decision" section, and the two links are right.

## Change map

| File | What it does now |
|---|---|
| `packages/copilot/ingest/adr.py` | New. One `adr:<number>` node per file in `docs/adr/`, and `explained_by` edges from descriptions that name `ADR-NNNN` |
| `packages/copilot/graph.py` | Runs it after dbt's ingester |
| `tests/test_graph.py` | A record without a decision, only the decision kept, a link to a missing record |
| `deployments/metrics-platform/tests/test_graph_lake.py` | 11 records, each with a decision; exactly two links |

## Flow

```mermaid
flowchart LR
  G[make graph] --> D[dbt.ingest] --> N[metric, measure and table descriptions]
  G --> A["adr.ingest (new)"]
  F["docs/adr/NNNN-*.md"] --> A
  N -->|names ADR-NNNN| A
  A --> C{every edge has both nodes?}
  A -->|no Decision section| X[node with NULL description] --> C
  C -->|yes| O[data/context.duckdb]
  C -->|no| E[GraphError, last graph kept]
```

## Tests

| File | Passed | Failed | Skipped |
|---|---|---|---|
| `tests/test_graph.py` | 4 | 0 | 0 |
| `deployments/metrics-platform/tests/test_graph_lake.py` | 7 | 0 | 0 |

`make lint` passes. I ran only these files. The coordinator reports a full `make test` pass (359) on #78, which contains this change.

## What I ran

`make graph`, on metrics-platform at the pin `70671bd`:

```text
nodes (100)
  adr             11
...
edges (218)
  explained_by     2
```

The nodes, with the length of each description:

```text
adr:0001  552   adr:0002  213   adr:0003  132   adr:0004  494
adr:0005  561   adr:0006  382   adr:0007 1298   adr:0008 7258
adr:0009 9158   adr:0010 1718   adr:0011  673
metric:chargeback_rate explained_by adr:0008
metric:net_revenue     explained_by adr:0008
adr:0008 holds "A lost chargeback reduces NR on the date of the original payment": True
```

I compared this with the files: 11 records, each with one `## Decision` heading, a title and a status. In the YAML, `chargeback_rate` and `net_revenue` are the only metric, measure or readable table descriptions that name a record. The other mentions are comments, or a `base` table.

## Acceptance criteria

| Criterion | Met | Evidence |
|---|---|---|
| One node per record at the pinned commit (now 11, not 10) | ✅ | `test_graph_lake.py::test_the_decision_records` |
| `net_revenue` and `chargeback_rate` are explained by `adr:0008` | ✅ | same test |
| No "Decision" section: NULL description, build continues | ✅ | `test_graph.py::test_a_record_without_a_decision_is_a_node_without_a_description` |
| Naming a missing record fails the build | ✅ | `test_graph.py::test_naming_a_record_that_does_not_exist_fails_the_build` |
| `make graph` shows the count | ✅ | What I ran |
| Cut at 1,500 characters | n/a | Dropped on purpose. The PR says why |

## Findings

None.

## Not checked

- The full `make test` on this branch by itself.
- How Claude uses the records: nothing serves the graph until #23.
