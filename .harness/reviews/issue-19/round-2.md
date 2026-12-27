# Round 2: PR #75, issue #19

Reviewed head: 059453aecdf3b1202b86b30ddb1e495163b5011e. Scope: the new test, and the merge of #74.

## Verdict

**Passed, 0 must-fix. Not an approval yet: that waits for Ajay's OK.** The must-fix from round 1 is fixed: every kind of link is now tested.

## Change map

| File | What changed since round 1 |
|---|---|
| `deployments/metrics-platform/tests/test_graph_lake.py` | `test_the_links_by_kind` counts `has_dimension`, `has_column` and `reads_table`, with the arithmetic |
| The rest | Came with #74 and `main`, by a merge without conflicts |

There is no flow diagram, because the graph's code didn't change since round 1.

## Tests

| File | Passed | Failed | Skipped |
|---|---|---|---|
| `tests/test_graph.py` | 1 | 0 | 0 |
| `deployments/metrics-platform/tests/test_graph_lake.py` | 6 | 0 | 0 |
| `tests/test_grade.py` | 64 | 0 | 0 |

`make lint` passes. CI's `test` was still running when I looked. I didn't run the full `make test` here: the coordinator reported it passing on #76's branch, which contains this one.

## What I ran

In a scratch copy, removing one kind of link at a time from `ingest/dbt.py`, then the 7 graph tests:

```text
nothing removed               7 passed
has_dimension                 1 failed, 6 passed
has_column                    1 failed, 6 passed
table reads_table table       1 failed, 6 passed
reads_column                  1 failed, 6 passed
uses_measure                  1 failed, 6 passed
```

In round 1 the first three removals passed. The expected counts (122, 42, 17) are the ones I worked out by hand from the YAML then, and `make graph` still gives 89 nodes and 216 edges.

## Criteria

| Criterion | | Evidence |
|---|---|---|
| Each kind of link is tested (round 1 must-fix) | ✅ | `test_the_links_by_kind`; "What I ran" |
| The issue's other criteria | ✅ | Round 1; the code didn't change and its tests pass |

## Findings

None. No thread is open.

## Not checked

Kinds of metrics that metrics-platform doesn't use today, as in round 1.
