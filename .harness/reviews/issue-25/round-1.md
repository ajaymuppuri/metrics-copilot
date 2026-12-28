# Review of #25, round 1

## Verdict

**Passed, 0 must-fix. Not an approval yet: that waits for Ajay's OK.** Reviewed `feb4367`. Every column of the three tables has a description in the graph, `get_context` still leaves nothing out that it gave before, and no eval changes meaning.

## Change map

| File | What it does now |
|---|---|
| `deployments/metrics-platform/source.yaml` | Pins `2b4791f` instead of `70671bd` |
| `packages/copilot/context.py` | A matched dimension brings its table column along (`reads_column`) |
| `deployments/.../test_graph_lake.py` | 55 columns instead of 42, and each lake column has a description |
| `deployments/.../test_context_lake.py` | "By plan tier" gives the column's description |
| `deployments/.../test_platform_diff_lake.py` | `<` is now `<=`: dbt's files list every column |
| `docs/background/metrics-platform-summary.md` | Ten event types, `plan_tier`, column counts, the gap that closed |
| `docs/decisions/0015-...md`, `0027-...md` | Status "built"; a line on a dimension's column |

## Flow

```mermaid
flowchart TD
  Y["dbt YAML at 2b4791f (new pin)"] --> G["make graph"]
  G --> C["55 column nodes, each described (new)"]
  Q["get_context(question)"] --> M["matches, at most 5"]
  M -- none --> N["message and the certified metrics"]
  M -- metric --> R["records, tables, inputs, measure"]
  M -- term --> T["its readings"]
  M -- dimension --> D["its column (new)"]
  C --> D
  R --> L{"20 nodes reached?"}
  T --> L
  D --> L
  L -- no --> O["related"]
  L -- yes --> X["left out, truncated: true"]
```

## Tests

| Test file | Passed | Failed | Skipped |
|---|---|---|---|
| `deployments/.../test_context_lake.py` | 69 | 0 | 0 |
| `deployments/.../test_graph_lake.py` | 10 | 0 | 0 |
| `deployments/.../test_platform_diff_lake.py` | 1 | 0 | 0 |
| `deployments/.../test_reference_check_lake.py` | 12 | 0 | 0 |
| `deployments/.../`, 6 other files | 32 | 0 | 0 |
| `tests/`, 16 files | 355 | 0 | 0 |

Every part of `make test`, run at the same time on the new lake: lint and the README check passed, 479 tests passed, none skipped, last line `24 passed, 0 failed, 1 rule`.

## What I ran

### Both graphs

`make graph` on each lake: `has_column` 42, then 55. Every other count is the same.

### The golden questions

`main`'s code with the old graph against this branch's with the new one, for all 25 questions, without a team and as each of the 4 teams (125 calls). Matches, glossary, rules and `truncated` are the same in all of them.

```text
growth in characters: 0 (70 calls), 367 (50 calls), 699 (5 calls)
699: gross-billed-by-plan-november, which adds column:core_metrics.daily_revenue.plan_tier; 7 nodes
```

### Does a column push something out?

Old and new code on the new graph, for 1,158 made-up questions: 1 to 3 metrics or terms with 2 or 3 dimensions. None lost a node it had before; the largest result has 20 nodes.

```text
net revenue by plan tier, region and currency
  before: 12 nodes, 3017 characters   now: 15 nodes, 3722 characters, not truncated
```

### Two descriptions of one dimension

I read all 13 pairs. Only `plan_tier` differs in substance: MetricFlow says the subscription active on the event date, the column says the invoiced subscription for an invoice line. On this lake they agree for all 717 invoice lines. The column's text matches the SQL.

### What changed between the pins

```text
rows of the three tables (count and hash)     equal
metrics and semantic models                   equal
model SQL                                     equal
table descriptions changed                    daily_revenue, revenue_events
column description reworded                   experiment_visitors.excluded
```

The rest is 13 new column declarations and the descriptions that were missing. No text changes a rule an eval rests on. `make references-check` passes on both lakes with the same output.

### The new test

```text
as built                          pass
one description removed           FAIL
one column missing from the graph FAIL
on the old lake                   FAIL (as it should)
```

`<=` is right: the documented columns now equal the lake's, and a documented column the lake lacks still fails.

## Acceptance criteria

| Criterion | | Evidence |
|---|---|---|
| Every column of the three tables has a description in the graph | ✅ | `test_graph_lake.py::test_every_column_of_the_tables_has_a_description`; "The new test" |
| The summary is corrected | ✅ | Ten event types are in `_revenue.yml`'s `accepted_values`; `plan_tier` matches ADR-0008 and the SQL; 17, 30 and 8 columns are in the lake |
| The eval lake's numbers don't change | ✅ | "What changed between the pins" |

## Findings

No must-fix. None of these is on a line of the diff.

1. **[suggestion]** `docs/background/metrics-platform-summary.md:3` still says it was checked at `e0fe005` on 2026-12-21, and "Once Phase 0 is built, evals run against one pinned commit". Proposed: "What metrics-platform contains, first checked on 2026-12-21 (commit `e0fe005`); the `core_metrics` tables and `plan_tier` checked again on 2026-12-28 (`2b4791f`)." and "Evals run against one pinned commit, and a weekly pull request here shows what changed since".
2. **[suggestion]** `AGENTS.md:35` says "Once team-aware definitions are built, a known team's own definition settles the reading". ADR-0015 now says they are built. Proposed: "A known team's own definition settles the reading". ADR-0016's status has the same "not built yet", though #54 and #55 are merged.
3. **[suggestion, for later]** `make platform-diff` compares column names and never table or column descriptions, so its report is empty here although two table descriptions and one column's were rewritten. These texts now reach Claude, so the report should list them (`definitions` and `describe` in `packages/evals/platform_diff.py`).
4. **[suggestion, for metrics-platform]** The `plan_tier` dimension in `_daily_revenue.yml` could say what the column says. Claude now gets both texts.

## Not checked

- How Claude uses the descriptions. `AGENTS.md` asks for an eval run when context changes; it waits for Ajay's go, as the pull request says.
- `make platform-diff` itself: I read its report and compared the two lakes on my own.
