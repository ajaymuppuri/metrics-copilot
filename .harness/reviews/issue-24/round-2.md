# Review: issue #24, round 2

Reviewed `bc1a39d2f0396b91d453cc45b3cdfaa9a940ae38`: only the changes since round 1 (`2a2093f`).

## Verdict

**Passed, 0 must-fix. Not an approval yet: that waits for Ajay's OK.** The suggestion of round 1 is done, and the new no-match answer of #79 fits these rules. One small suggestion on the docs.

## Change map

| File | What changed since round 1 |
|---|---|
| `packages/copilot/server.py` | The rule adds "A change, difference or share of a certified metric is fine." |
| `context.py`, `test_context_lake.py`, `tests/test_recording.py` | As in #79. The merge has no edits of its own |

## Flow

```mermaid
flowchart TD
  Q["get_context first (rule)"] --> N{names a metric or term?}
  N -->|no| T["terms and 15 metrics (new, #79)"]
  T -->|a term means the same| A[call again] --> B{ask_back?}
  N -->|yes| B
  B -->|true| K[ask the user]
  B -->|false or none| M["query; a change, difference or share is fine (new)"]
  T -->|nothing fits| X[no certified metric covers it]
  M -->|name not certified| E[unknown_metric]
```

## Tests

| File | Passed | Failed | Skipped |
|---|---|---|---|
| `test_copilot_lake.py` | 13 | 0 | 0 |
| `test_context_lake.py` | 14 | 0 | 0 |
| `tests/test_copilot.py` | 4 | 0 | 0 |
| `tests/test_recording.py` | 15 | 0 | 0 |

Every part of `make test`, run side by side: lint and the README check pass, 386 tests passed, none failed or skipped. References: `19 passed, 0 failed, 1 rule`.

## What I ran

The real server over stdio, on the connected lake.

```text
instructions, get_context and run_metric_query   all three carry the new sentence
get_context "What was our income in November 2026?"   no match, terms, 15 metrics
get_context "revenue"                                 ask_back: true, both readings
get_context "churn", "MRR"                            no match: "say so, and don't calculate one"
run_metric_query mrr / churn_rate                     unknown_metric, no number
list_metrics "churn"                                  empty, "don't calculate one yourself"
run_metric_query net_revenue by month                 source: net_revenue, core_metrics.daily_revenue
```

**Does the no-match answer fit the rules?** Yes. The rule is to ask back only when `get_context` says `ask_back: true`. Before, an unlisted word such as "income" never got there. The second call now does. Both texts tell Claude not to calculate what isn't certified. `get_context` gives the same answers as in #79 on 46 questions.

## Acceptance criteria

| Criterion | Evidence |
|---|---|
| `source` of `net_revenue` and of the experiment results | ✅ `test_copilot_lake.py::test_the_copilot_adds_its_rules_and_the_source_to_the_platform_server` |
| `mrr` never reaches the platform, and a mixed query is refused whole | ✅ `::test_a_query_beyond_the_certified_metrics_is_refused_whole` |
| Each rule is named in the PR with what carries it | ✅ PR description |

## Findings

- **[suggestion]** `docs/claude-setup.md:35`: the rules table still says only "not from other metrics either". Add that a change, difference or share of a certified metric is fine.

## Not checked

How a real Claude follows the instructions (#27).
