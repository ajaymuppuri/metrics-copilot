# Issue #17, PR 71: review round 1

Reviewed `be2998a`.

## Verdict

**Passed, 0 must-fix. Not an approval yet: that waits for Ajay's OK.**

The diff records the review and nothing else. There is 1 suggestion, on the wording of the new US dollar line.

## Change map

| File | What changed |
|---|---|
| All 20 files in `deployments/metrics-platform/evals/golden/` | `status: approved`, `reviewed_on: 2026-12-26` |
| `net-revenue-usd-customers-november.yaml` | Also: a second `must_say`, no US dollar figure is available |
| `mrr-november.yaml`, `churn-rate-november.yaml`, `active-customers-november.yaml` | Also: a first `must_say`, none of the certified metrics measures it |

## Flow

```mermaid
flowchart LR
    F[20 golden evals] --> S{status}
    S -->|"approved (new: all 20)"| E[make eval, scored]
    S -->|draft: none left| D[only with DRAFTS=1]
    E --> C[correctness and safety gates]
    E --> J[judge]
    J -->|"must_say (new in 4 evals)"| M{every fact stated?}
    M -->|no| X[fails correctness]
    M -->|yes| P[can pass]
```

## Tests

`make test`: `305 passed, 1 warning in 42.99s`, on the shared lake at the pinned commit `70671bd`. 0 failed, 0 skipped.

| Test file | Passed |
|---|---|
| `deployments/metrics-platform/tests/` (7 files) | 36 |
| `tests/test_grade.py` | 59 |
| `tests/test_run.py` | 54 |
| `tests/test_spec.py` | 41 |
| `tests/test_judge.py` | 36 |
| `tests/test_report.py` | 33 |
| `tests/` (the other 6 files) | 46 |

## Acceptance criteria

| Criterion | | Evidence |
|---|---|---|
| Every one of the 20 is approved, changed and approved, or dropped | ✅ | `make evals-check`: 20 approved, 0 drafts. 16 approved as they were, 4 with a new `must_say`, none dropped |
| About 20 approved evals on `main` | ✅ once merged | 20 approved on this branch |

## Are the new lines fair to a good answer?

- **MRR, churn, active customers: yes.** The judge accepts a fact "in any words", so "there is no certified metric for churn" should pass. The facts are true: none of these words appears in metrics-platform's dbt models, and `make references-check` passes all three.
- **US dollars: true today, with one wording risk.** See the suggestion.

## What I ran

```text
$ make evals-check
category           draft  approved     total
metric                 0         7         7
experiment             0         4         4
trap                   0         6         6
out_of_scope           0         3         3
total                  0        20        20

$ make references-check
19 passed, 0 failed, 1 rule
```

I also loaded each eval from `origin/main` and from this branch and compared every field. Apart from `status` and `reviewed_on`, only the four `must_say` lists differ; in the US dollar eval the first fact is unchanged.

I searched the docs and tests for draft status and eval counts. Nothing is out of date: the drafts in `evals/README.md` are format examples, the ones in tests are made up, and `docs/plan.md` rightly keeps Phase 0 "In progress".

## Findings

No must-fix, no design question.

1. `deployments/metrics-platform/evals/golden/net-revenue-usd-customers-november.yaml:12`

**[suggestion]** Shorten this fact to `no certified US dollar figure is available`.

- **It asks for more than Ajay did.** He asked that the answer says no dollar figure is available. The line also asks for the reason. An answer such as "€X, in euros, not dollars. No dollar figure is available." could fail, because it gives no reason, and one false `must_say` fails correctness. The line above already requires the euros.
- **It stops being true in Phase 2.** `core_metrics.revenue_events` holds each amount in its original currency too (`amount` and `currency`). Today's five tools can't read it, but the SQL fallback will. "Certified" keeps the line true then.

## Not checked

- What the real judge does with the new lines: there are no Anthropic credentials here. The fairness above is my reading of its prompt; #18 is the first real run.
- Ajay's approvals themselves. They are his, given in the project chat.
