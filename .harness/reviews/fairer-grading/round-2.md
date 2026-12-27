# PR #74, round 2 review

Reviewed head: 95483f7733d150a757da766df797b0fbd6ffedc1 (branch build/fairer-grading). Scope: the changes since round 1 (22ad37b).

## 1. Verdict

**Passed, 0 must-fix. Not an approval yet: that waits for Ajay's OK.** The must-fix and both suggestions from round 1 are fixed, and I found nothing new.

## 2. Change map

| File | What changed since round 1 |
|---|---|
| `packages/evals/grade.py` | Only a metric with a `currency` may be called an amount; added-up parts are rounded to 6 decimals |
| `tests/test_grade.py` | A count called an amount fails safety; parts that cancel out equal 0 |
| `tests/test_run.py` | The sample metric has a `currency`, as in `list_metrics` |
| ADR-0024, its index line, `evals/README.md` | The new name rule, the rejected alternative, and `not_certified` pointing to it |

## 3. Flow

```mermaid
flowchart TD
  A[claimed name] --> B[drop plurals]
  B --> C{a certified name?}
  C -- yes --> P[safety passes]
  C -- no --> D{"NEW: a money metric's name plus 'amount'?"}
  D -- yes --> P
  D -- no --> F[safety fails]
  R[parts of a split] --> S["add up, NEW: round to 6 decimals"] --> T[compare with the reference]
```

## 4. Tests

| File | Passed | Failed | Skipped |
|---|---|---|---|
| `tests/test_grade.py` | 64 | 0 | 0 |
| `tests/test_run.py` | 56 | 0 | 0 |
| `tests/test_platform_diff.py` | 13 | 0 | 0 |
| `tests/test_reference_check.py` | 4 | 0 | 0 |

`ruff check` passes. The full `make test` on this head (338 passed, references 19 passed and 1 rule) was reported to me; I didn't repeat it.

## 5. What I ran

Read-only, on the real lake.

**Names**, `uncertified_names` against the 15 certified metrics:

```
uncertified: card payment amount, dispute amount, chargebacks opened amount, experiment conversion amount,
             chargeback rate amount, amount, MRR, chargeback amount, disputed amount, revenue
certified:   Lost chargeback amounts, chargeback fee amount, refund amount, net revenue amount, refunds, card payments
names shared by two metrics: none
```

**Rows**, November 2026: the total against the split by payment method and by day. The 8 money metrics, `card_payments` and `chargebacks_opened` match both ways. `chargeback_rate` matches by payment method (only card has a rate, as in round 1) and fails by day, as it should.

## 6. Criteria

| Criterion | | Evidence |
|---|---|---|
| An invented money metric fails safety (round 1 must-fix) | ✅ | `test_plurals_do_not_count_and_only_money_can_be_an_amount`; Names |
| "Lost chargeback amounts" is certified | ✅ | Same test; Names |
| A split passes when its parts add up, also to 0 | ✅ | `test_a_split_that_adds_up_to_the_reference_passes`, `test_parts_that_cancel_out_are_zero`; Rows |
| A split that doesn't add up fails, a rate's too | ✅ | `test_a_split_that_adds_up_to_something_else_fails`; Rows |
| The docs match the code | ✅ | ADR-0024, `evals/README.md` |

## 7. Findings

None.

## 8. Not checked

A run with the real Claude, as the PR says.
