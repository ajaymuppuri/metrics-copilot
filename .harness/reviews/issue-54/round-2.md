# Review of #54, round 2

## Verdict

**APPROVE, 0 must-fix.** Both must-fix findings from round 1 are fixed, and each has a test that fails without the fix. The fixes broke nothing.

Reviewed head: `7de4931`. Round 1 covers the rest of the pull request; this round covers what changed since `6d09496`.

## Change map

| File | What changed since round 1 |
|---|---|
| `packages/evals/reference_check.py` | An eval keeps the warnings of all its queries, joined with `; ` |
| `packages/evals/spec.py` | A `metrics` reference with a `limit` and no `order_by` is invalid |
| `deployments/metrics-platform/tests/test_reference_check_lake.py` | Two useless filters in one eval; `differ` with two of three values the same |
| `tests/test_spec.py`, `tests/test_grade.py` | A test for the new rule; two limit tests got an `order_by` |
| `evals/README.md`, `docs/decisions/0018-eval-format.md` | The new rule, and how spaces and punctuation are compared |

## Flow

```mermaid
flowchart TD
  A["make references-check"] --> B{"limit without order_by? (new)"}
  B -- yes --> X["names the file, exit 1, nothing runs"]
  B -- no --> C["every query of an eval runs"]
  C --> D{"any query broken?"}
  D -- yes --> F["FAIL line, exit 1"]
  D -- no --> P["passed"]
  C --> W{"where changes nothing?"}
  W -- "yes, for each query (new)" --> WW["one WARN line with all of them"]
```

`make evals-check` applies the new rule too, without a lake.

## Tests

| File | Passed | Failed | Skipped |
|---|---|---|---|
| `deployments/metrics-platform/tests/test_reference_check_lake.py` | 12 | 0 | 0 |
| `tests/test_reference_check.py` | 3 | 0 | 0 |
| `tests/test_grade.py` | 56 | 0 | 0 |
| `tests/test_spec.py` | 40 | 0 | 0 |
| `deployments/metrics-platform/tests/test_agent.py` | 13 | 0 | 0 |
| `deployments/metrics-platform/tests/test_grading_lake.py` | 3 | 0 | 0 |
| `deployments/metrics-platform/tests/test_lake.py` | 3 | 0 | 0 |
| `tests/test_platform.py` | 9 | 0 | 0 |
| `tests/test_extract.py` | 8 | 0 | 0 |
| `tests/test_checkout_platform.py` | 6 | 0 | 0 |
| `tests/test_project.py` | 3 | 0 | 0 |

`make test`: `156 passed, 1 warning in 37.89s`, then `No evals with a reference to check.` CI on `7de4931`: `test` succeeded.

## Acceptance criteria

| Criterion | | Evidence |
|---|---|---|
| Every case in the issue is tested | ✅ | The table in [round 1](round-1.md#acceptance-criteria); those tests still pass. The gap it named, a warning for every query, is closed by `test_every_query_keeps_its_warning` |
| Runs without an Anthropic key, never edits an eval file | ✅ | `test_the_command_prints_each_failure_and_exits_1_without_editing`, and the first run below |

## What I ran

**The command**, on three evals in a temporary folder, without `ANTHROPIC_API_KEY`: two queries with useless filters, `differ` with two of three the same, and a `limit` with an `order_by`.

```text
WARN two: query 1: the same rows without its where; query 2: the same rows without its where
3 passed, 0 failed, 0 rule
```

The same, with the `order_by` taken out:

```text
top.yaml: reference.0.metrics: Value error, a limit needs an order_by     (exit 1)
```

**Each fix undone**, in a temporary clone, with the four test files it touches:

| Undone | Result |
|---|---|
| The joined warnings | `test_every_query_keeps_its_warning` fails |
| `all` to `any` in the `differ` rule | `test_references_that_hold_pass` and one more fail |
| The `limit` rule in `spec.py` | `test_rejects_an_invalid_golden_eval[... a limit needs an order_by]` fails |

**The two changed tests in `tests/test_grade.py`** needed the `order_by`: the old versions fail on the new rule. They still prove the same thing, because breaking either half of the limit condition in `unusable` makes one of them fail.

**Claude's own queries** never go through this rule: only references are read into `MetricsQuery`.

**Trial merge with PR 65** (`bb16547`): no conflict, `194 passed`, and `make lint` passes.

## Findings

None. All five threads from round 1 are settled. The suggestion about one useless filter among several was declined: the issue asks only about the whole `where`.

## Not checked

- An experiment with real visitors: the lake has none.
- The real golden evals: they come with #16.
