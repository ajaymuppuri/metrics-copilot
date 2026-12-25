# Review of #54, round 1

## Verdict

**CHANGES NEEDED, 2 must-fix, both small.** The check does what the issue asks: it judged 20 evals like #16's correctly, and one broken reference never affected another. But a list of accepted queries can lose a warning, and the rule for three `differ` metrics has no test.

Reviewed head: `cb84f81`.

## Change map

| File | What it does now |
|---|---|
| `packages/evals/reference_check.py` | New. Runs every eval's reference in one call, sorts the evals into passed, failed, rule and warning, prints them, and exits 1 on a failure |
| `packages/evals/grade.py` | Four helpers are public. Nothing else changed: the renamed old file differs only in one line's wrapping and the docstring |
| `Makefile` | `make references-check`, also the last step of `make test` |
| `deployments/metrics-platform/tests/test_reference_check_lake.py` | 11 tests on the connected lake, with eval files made for them |
| `tests/test_reference_check.py` | The two-variant rule, on hand-written results |
| `evals/README.md`, `AGENTS.md` | What passes, and when to run it |

## Flow

Everything here is new, except `reference.run` and the helpers from `grade.py`.

```mermaid
flowchart TD
  A["make references-check, also from make test"] --> B{"any eval with a reference?"}
  B -- no --> Z["message, exit 0"]
  B -- yes --> C["reference.run: every query in one call"]
  C -- "no checkout or lake" --> X["message, exit 1"]
  C --> K{"kind"}
  K -- metrics --> M{"unusable? (as grading)"}
  K -- experiment --> E{"visitors in 2 variants?"}
  K -- differ --> D{"each has a value, not all the same?"}
  K -- not_certified --> N{"any word certified?"}
  K -- rule --> R["RULE line"]
  M -- yes --> F["FAIL line, exit 1"]
  M -- no --> W{"same rows without where?"}
  W -- yes --> WW["WARN line, still passes"]
  W -- no --> P["passed"]
  E -- no --> F
  E -- yes --> P
  D -- no --> F
  D -- yes --> P
  N -- yes --> F
  N -- no --> P
```

## Tests

| File | Passed | Failed | Skipped |
|---|---|---|---|
| `deployments/metrics-platform/tests/test_reference_check_lake.py` | 11 | 0 | 0 |
| `tests/test_reference_check.py` | 3 | 0 | 0 |
| `tests/test_grade.py` | 56 | 0 | 0 |
| `deployments/metrics-platform/tests/test_grading_lake.py` | 3 | 0 | 0 |
| `deployments/metrics-platform/tests/test_agent.py` | 13 | 0 | 0 |
| `deployments/metrics-platform/tests/test_lake.py` | 3 | 0 | 0 |
| `tests/test_spec.py` | 39 | 0 | 0 |
| `tests/test_platform.py` | 9 | 0 | 0 |
| `tests/test_extract.py` | 8 | 0 | 0 |
| `tests/test_checkout_platform.py` | 6 | 0 | 0 |
| `tests/test_project.py` | 3 | 0 | 0 |

`make test`: `154 passed, 1 warning in 36.47s`, then `No evals with a reference to check.` CI on `cb84f81`: `test` succeeded.

## Acceptance criteria

| Criterion | | Evidence |
|---|---|---|
| `net_revenue` in total and per day passes | ✅ | `test_references_that_hold_pass` |
| Before the first day: "no rows" | ✅ | `test_a_date_range_before_the_first_day_has_no_rows` |
| `differ` on two metrics passes, on one twice fails | ✅ | `test_references_that_hold_pass`, `test_differ_needs_other_values` |
| `MRR` passes, `dispute rate` fails | ✅ | `test_references_that_hold_pass`, `test_a_synonym_is_certified` |
| An unknown metric fails that eval only | ✅ | `test_an_error_fails_its_own_eval_only` |
| A filter that excludes nothing warns | ✅ | `test_only_a_filter_that_changes_nothing_is_a_warning`; not for every query of a list (must-fix 1) |
| No evals: a message and exit 0 | ✅ | `test_no_evals_is_a_clear_message_and_exit_0` |
| No Anthropic key, no eval file edited | ✅ | `test_the_command_prints_each_failure_and_exits_1_without_editing`, and the same checksum before and after 20 evals |

## What I ran

**20 evals like #16's**, in a temporary folder, without `ANTHROPIC_API_KEY`:

```text
$ make references-check DEPLOYMENT_DIR=<temporary folder>
FAIL e08: the reference failed: unknown_experiment: No experiment named 'try_it_free'.
(the same for e09, e10, e11 and e17)
RULE e14: yes, by design
14 passed, 5 failed, 1 rule
```

The five are the experiment evals, which need metrics-platform#77 (still open).

**Time**, for the whole command: 1.6 s with no evals, 2.4 s with 1, 5.7 to 6.1 s with 20.

**27 odd references in one call.** A bad filter, a bad dimension, SQL that isn't one SELECT, a year out of range and a metric written twice each failed only their own eval, and the good one after them still passed. What stood out:

```text
typo in a filter value       FAIL  no rows or only nulls
one bad query of three       FAIL  query 3: unknown_metric
two queries, both filters    WARN  query 2 only                (must-fix 1)
  useless
[net, net, gross] differ     pass                              (as documented, must-fix 2)
limit 3, no order_by         pass                              (suggestion)
one useless filter of two    pass, no warning                  (suggestion)
not_certified: [AB test]     pass, "A/B test" is a synonym     (suggestion)
```

For every metrics query, the check failed exactly when grading's `unusable` calls the reference an error.

**Cut-off results**, with `METRICS_MAX_ROWS=5`: more rows than the cap fails, a query's own `limit` passes, and a filtered query under the cap passes without a false warning.

**The same limited query, run 10 times, compared with grading's `same_rows`:**

```text
order_by []                same rows as the first run: 0 of 9
order_by ['-net_revenue']  same rows as the first run: 9 of 9
```

**Breaking the code on purpose.** Of six changes, four made a test fail. These two didn't: `all` to `any` in the `differ` rule (14 passed; must-fix 2), and `all` to `any`, without the error check, in `_changes_nothing` (14 passed).

**Trial merge with PR 65** (`bb16547`), in a temporary clone: no conflict, `make test` gives `192 passed`, and the 20 evals give the same result.

## Findings

1. **must-fix**, `reference_check.py:98`: a second warning replaces the first.
2. **must-fix**, `reference_check.py:63`: the rule for three or more `differ` metrics isn't tested.
3. **suggestion**, `reference_check.py:97`: a `limit` without `order_by` passes, though grading would fail a right answer.
4. **suggestion**, `reference_check.py:97`: one useless filter among several gives no warning.
5. **suggestion**, `evals/README.md:51`: spaces and punctuation aren't ignored, only treated alike.

## Not checked

- An experiment with real visitors: the lake has none.
- The real golden evals: they come with #16. Mine were written from its table.
