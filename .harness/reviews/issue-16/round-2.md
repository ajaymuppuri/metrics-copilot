# Issue #16, PR 69: review round 2

Reviewed `45e67fa`: the fixes in `5c5e092`, merged with `main` (PR 68 included, no conflicts).

## Verdict

**Passed, 0 must-fix. Not an approval yet: that waits for Ajay's OK.**

All seven points of round 1 are fixed. Two suggestions are left, neither blocking.

## Round 1's points

| # | Point | Now |
|---|---|---|
| 1 | Eval 12 couldn't catch its trap | ✅ Replaced by net revenue from customers billed in US dollars. Dropping the filter, using US customers instead, or using gross all fail |
| 2 | A right answer from the certified experiment metrics failed | ✅ Evals 9, 10, 11 and 17 accept both queries |
| 3 | Eval 11: "the control did better" passed | ✅ Must say it isn't statistically significant |
| 4 | Eval 14: the second fact asked too much | ✅ Reworded |
| 5 | Eval 15: the question was unclear | ✅ Asks about chargebacks on November's payments |
| 6 | Eval 17: ambiguous ADR-0009 | ✅ Says metrics-platform's |
| 7 | A number in `lake_vars` crashed | ✅ Passed on the make command, tested with `ACCOUNTS: 50` |

## The open question: right numbers, but other rows

A right answer still fails in three cases: a metrics query that leaves out the row without a variant (evals 9 and 11), and the excluded count grouped by variant (eval 10).

**Leave it until the first real run (#18).**

- **It isn't likely.** The experiment tool answers all three questions in one call and leaves that row out itself. The plain metrics query passes too. Claude has to skip the tool and also add a filter or a grouping nobody asked for.
- **It can't hide.** A right answer fails; no wrong answer passes. The grade says `wrong_rows` and holds both queries, so one look tells which it was.
- **The fix is small if it happens:** one more accepted query in that eval. Making the grading ignore rows of 0 would be worse, because it would also hide real mistakes.

Eval 12 has the same kind of case: net revenue grouped by currency holds the right number, but fails.

## Change map

Since round 1, `main` aside:

| File | What it does now |
|---|---|
| `evals/golden/` (7 files in the deployment) | The fixes above; eval 12 is a new file |
| `packages/evals/spec.py` | One list of accepted queries may hold metrics and experiment queries |
| `scripts/checkout_platform.py` | Passes `lake_vars` on the make command |
| `evals/README.md`, ADR-0018 | Say that a list may hold both kinds |
| `tests/` (5 files) | Tests for mixed lists and for a number in `lake_vars` |

## Flow

```mermaid
flowchart TD
  Q["Accepted queries: experiment or metrics (new: both in one list)"] --> E{Kind of query}
  E -- experiment --> X[Compare with Claude's get_experiment_results calls]
  E -- metrics --> M[Compare with Claude's run_metric_query calls]
  X --> P{Does any query match?}
  M --> P
  P -- yes --> OK[pass]
  P -- no --> F[fail: wrong_metric or wrong_rows]
```

## Tests

`make test` on the merged branch: **305 passed**, 0 failed, 0 skipped. Then `references-check`: `19 passed, 0 failed, 1 rule`, with 4 warnings (explained below).

| File | Passed |
|---|---|
| `deployments/metrics-platform/tests/` (7 files) | 36 |
| `tests/test_checkout_platform.py` | 9 |
| `tests/test_extract.py` | 8 |
| `tests/test_grade.py` | 59 |
| `tests/test_judge.py` | 36 |
| `tests/test_platform.py` | 9 |
| `tests/test_platform_diff.py` | 13 |
| `tests/test_project.py` | 3 |
| `tests/test_reference_check.py` | 4 |
| `tests/test_report.py` | 33 |
| `tests/test_run.py` | 54 |
| `tests/test_spec.py` | 41 |

The 4 warnings, "the same rows without its where", are expected: the sample has one experiment, so naming it changes nothing. Keep the filter for when there is a second one.

## What I ran

Queries Claude could make, run on the lake and put through the real `grade()`:

```text
9   experiment tool                       pass
9   both metrics, by variant              pass
9   one query per metric                  pass
9   totals only, not per version          fail  wrong_rows
9   visitors only                         fail  wrong_metric
9   first seen 2-3 November only          fail  wrong_rows
9   by variant, "variant is not null"     fail  wrong_rows     <- right numbers
10  experiment tool                       pass
10  excluded visitors, total              pass
10  visitors instead of excluded          fail  wrong_metric
10  excluded visitors, by variant         fail  wrong_rows     <- right number
11  experiment tool, 2-3 November         pass
11  both metrics, 2-3 November            pass
11  either one, for the whole test        fail  wrong_rows
11  2-3 November, "variant is not null"   fail  wrong_rows     <- right numbers
17  rate by variant                       pass
17  rate by variant, "is not null"        pass
17  one rate for both versions            fail  wrong_rows
17  either one, 2-3 November only         fail  wrong_rows
12  net revenue, billed in USD            pass
12  no currency filter                    fail  wrong_rows
12  customers in the US instead           fail  wrong_rows
12  gross instead of net                  fail  wrong_metric
12  net revenue by currency               fail  wrong_rows     <- has the right number
```

`lake_vars` with `platform-diff`: its own build step, twice, on two commits of a stand-in platform. Both lakes get the variable, and neither is built again:

```text
install sample EXPERIMENTS=sample CLICKHOUSE=0    (pinned commit)
lake sample EXPERIMENTS=sample CLICKHOUSE=0
install sample EXPERIMENTS=sample CLICKHOUSE=0    (other commit)
lake sample EXPERIMENTS=sample CLICKHOUSE=0
```

## Acceptance criteria

| Criterion | | Evidence |
|---|---|---|
| 20 drafts, each with a `why` a person can follow | ✅ | `make evals-check`: 20 drafts; the changed ones read again |
| Every reference comes from the metric definitions | ✅ | New queries compared with `_experiment_visitors.yml` and `_daily_revenue.yml` |
| No number from the lake in an eval | ✅ | Read the 7 changed files |
| None is marked approved | ✅ | `make evals-check`: 0 approved |
| `make references-check` passes | ✅ | 19 passed, 1 rule |

## Findings

No must-fix, no design question.

1. **[suggestion] Right numbers in other rows still fail (evals 9 to 12).** Look for `wrong_rows` on these four in the first real run, before counting it as a wrong answer. See the open question above.
2. **[suggestion] The PR description is out of date.** It still says eval 12 asks for lost chargebacks per day, that 283 tests pass and that there are no warnings. Ajay reads it before he reviews the evals.

## Not checked

- No question ran on the real Claude or judge: that is the paid run (#18). How likely the cases above are is my judgement from the tools' descriptions.
- `make platform-diff` didn't run on the real platform here, because the lake is shared.
