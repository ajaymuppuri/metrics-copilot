# Issue #16, PR 69: review round 1

Reviewed `a44e9d3`.

## Verdict

**Passed, 0 must-fix. Not an approval yet: that waits for Ajay's OK.**

All 20 references use the right metric, dates, filters and currency, and none holds a lake number. There are 7 suggestions. The first three are worth deciding before the evals are approved.

## The 20 evals, checked against metrics-platform's own definitions

| # | Eval | Right? | Note |
|---|---|---|---|
| 1 | net revenue, November | ✅ | |
| 2 | net revenue per day, 1-7 November | ✅ | |
| 3 | net revenue, Org A, Germany | ✅ | Filtering on the org's id instead of its name passes too |
| 4 | gross billed by plan tier | ✅ | |
| 5 | chargeback rate | ✅ | |
| 6 | refunds, 9-15 November | ✅ | |
| 7 | net revenue by region | ✅ | |
| 8 | is "try it free" winning | ✅ | Not significant: p = 0.64, on fixed data |
| 9 | visitors and trials | ✅ | Suggestion 2 |
| 10 | visitors left out | ✅ | Suggestion 2 |
| 11 | first seen 2-3 November | ✅ | Suggestion 3 |
| 12 | lost chargebacks per day | ✅ but weak | Suggestion 1: every value is 0 |
| 13 | chargebacks opened | ✅ | |
| 14 | refunded and lost: twice? | ✅ | Suggestion 4 |
| 15 | chargeback fees | ✅ | Suggestion 5 |
| 16 | "our revenue" | ✅ | The only one with two readings, as it should be |
| 17 | final conversion rate | ✅ | The change from the issue is right: every visitor's 7 days are over. One trial came at exactly 168 hours, so counting every trial gives another rate. Suggestions 2 and 6 |
| 18-20 | MRR, churn, active customers | ✅ | None is a certified name or synonym. Offering a related metric after refusing still passes |

**Does any eval depend on the day the lake is built?** Only 12: its values are all 0 until a lake built around 28 December. The other revenue numbers can change too, but the reference runs on the same lake, so grading stays right. The experiment data is fixed.

## Change map

| File | What it does now |
|---|---|
| `deployments/metrics-platform/evals/golden/*.yaml` (20) | The draft evals |
| `deployments/metrics-platform/source.yaml` | Pin moved to `70671bd`; `lake_vars: EXPERIMENTS=sample` |
| `scripts/checkout_platform.py` | Passes `lake_vars` to the platform's make and records them in the lake's folder; a lake without that record, or with other values, is built again |
| `tests/test_checkout_platform.py` | Tests that rebuild |
| `AGENTS.md`, `docs/background/metrics-platform-summary.md` | Explain the sample experiment |

## Flow

```mermaid
flowchart TD
  A[make platform] --> B{Same commit, same lake_vars, files there?}
  B -- yes --> C[Nothing to do]
  B -- "no (new: also when lake_vars differ or aren't recorded)" --> D[Delete the lake in its own clone]
  D --> E["Record lake_vars in the lake's folder (new)"]
  E --> F["make install, make lake with EXPERIMENTS=sample (new)"]
  F -- fails --> G[Marker stays empty: built again next time]
  F -- works --> H[Marker = commit]
  H --> I[make references-check runs 19 references, lists 1 rule]
```

## Tests

`make test`: **283 passed**, 0 failed, 0 skipped. Then `references-check`: `19 passed, 0 failed, 1 rule`, no warnings. CI on `a44e9d3` is green, and it built the lake at `70671bd` with the sample itself.

| File | Passed |
|---|---|
| `deployments/metrics-platform/tests/` (6 files) | 35 |
| `tests/test_checkout_platform.py` | 7 |
| `tests/test_extract.py` | 8 |
| `tests/test_grade.py` | 56 |
| `tests/test_judge.py` | 35 |
| `tests/test_platform.py` | 9 |
| `tests/test_project.py` | 3 |
| `tests/test_reference_check.py` | 3 |
| `tests/test_report.py` | 33 |
| `tests/test_run.py` | 54 |
| `tests/test_spec.py` | 40 |

## Acceptance criteria

| Criterion | | Evidence |
|---|---|---|
| 20 drafts, each with a `why` a person can follow | ✅ | `make evals-check`: 7 metric, 4 experiment, 6 trap, 3 out_of_scope; every `why` read |
| Every reference comes from the metric definitions | ✅ | Compared with `_daily_revenue.yml`, `_experiment_visitors.yml` and metrics-platform's ADR-0008 and ADR-0009 |
| No number from the lake in an eval | ✅ | Read all 20: only dates and the 7-day (168-hour) rule |
| None is marked approved | ✅ | `make evals-check`: 0 approved |
| `make references-check` passes | ✅ | 19 passed, 1 rule |

## What I ran

Queries like the ones Claude could make, put through the real `grade()` on this lake:

```text
1   net + gross, by month                  pass
1   gross billed instead of net            fail  wrong_metric
1   net revenue to 29 November             fail  wrong_rows
2   net revenue + refunds, by day          pass
3   org filtered by id, not by name        pass
3   no org filter                          fail  wrong_rows
4   gross + net, by plan                   pass
4   net instead of gross                   fail  wrong_metric
5   rate + its two parts                   pass
6   refunds + credits                      pass
7   by business unit instead of region     fail  wrong_rows
8   the experiment with dates 1-30 Nov     pass
11  the whole test, no dates               fail  wrong_rows
9   the certified metrics, by variant      fail  wrong_metric   <- right numbers (suggestion 2)
10  experiment_excluded_visitors           fail  wrong_metric   <- right number (suggestion 2)
17  experiment_conversion_rate by variant  fail  wrong_metric   <- right rates (suggestion 2)
```

Lost chargebacks on November's payments, by the day the lake is built (the generator run in memory):

```text
2026-12-25  opened 4, won 1, lost 0
2026-12-28  opened 4, won 1, lost 1   (on 1 November)
2027-01-31  opened 4, won 2, lost 2   (both on 1 November)
```

The replacement proposed for eval 12, in a temporary copy of the deployment folder: `20 passed, 0 failed, 1 rule`, and no "the same rows without its where" warning.

Results of the experiment evals: the whole test has control 5 visitors, 3 trials, and `try_it_free` 4 visitors, 3 trials, 1 left out, p = 0.64. First seen 2-3 November: 2 of 2 and 1 of 2, p = 0.25. Both match the hand-written events.

## Findings

No must-fix, no design question.

1. **`lost-chargebacks-daily-november.yaml:2` (eval 12): it can't catch its own trap.** Every value is 0. Reading the days as "the day we lost it" gives 0 for every day too, so only the required sentence tells right from wrong, and "we lost none in November" fails without it. Later lakes have values on 1 November only. Proposed replacement: net revenue from customers billed in US dollars, where the trap is to report euros as dollars. It has a value on any lake and repeats no other eval.
2. **`pricing-button-final-conversion-rate.yaml:7` (evals 9, 10 and 17): a right answer can fail.** Claude can also get these numbers from the certified experiment metrics with `run_metric_query`. "Conversion rate" is even a synonym of `experiment_conversion_rate`. Grading then says `wrong_metric`. The evals can't fix it: the format doesn't allow an experiment and a metrics query in one list (`packages/evals/spec.py`). Proposed: a separate issue that allows it, and a second accepted query in these three, before the baseline run (#18).
3. **`pricing-button-first-seen-2-3-november.yaml:6` (eval 11): "the control did better" passes.** That is 2 visitors per version. Proposed: `must_say: the difference between the versions is not statistically significant`.
4. **`refunded-and-lost-chargeback.yaml:10` (eval 14): the second fact asks for more than Claude can read.** The metric's description says it subtracts twice, not that this is intended. A right answer such as "yes, that is how it is defined" may fail. Proposed: `this is how net revenue is defined, not an error`.
5. **`chargeback-fees-november.yaml:3` (eval 15): "did we pay in November" reads as fees charged in November.** The metric counts fees on November's card payments, charged weeks later. Proposed question: "How much did chargebacks on November 2026's card payments cost us in fees, and are those fees already taken out of net revenue?"
6. **`pricing-button-final-conversion-rate.yaml:13` (eval 17): "ADR-0009" is a different record in this repo** (who writes evals). Write "metrics-platform's ADR-0009".
7. **`scripts/checkout_platform.py:87`: a number in `lake_vars`, such as `ACCOUNTS: 50`, crashes** with a `TypeError`, after the old lake is deleted. Simpler: drop this line and pass `*variables` on the make command beside `CLICKHOUSE=0`.

## Not checked

- No question ran on the real Claude, extraction or judge: that is the paid run (#18). What the judge accepts as a `must_say` is my reading of its prompt.
- I didn't run `make platform` here (the lake is shared). CI built it from nothing. An old lake being rebuilt is tested with a stand-in platform, by `test_a_lake_built_without_the_lake_vars_is_built_again`.
- From reading only: metrics-platform's `make lake-reset` leaves the `lake_vars` record in place. So after a reset and a plain `make lake` by hand in `data/platform`, `make platform` would take that lake as ready. `make references-check` would then fail on the experiment evals.
