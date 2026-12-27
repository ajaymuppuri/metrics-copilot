# PR #74, round 1 review

Reviewed head: 2b37c88206786b28aa35fce3cfc090c47f21f4bf (branch build/fairer-grading). There is no issue: the criteria come from the PR text and ADR-0024.

## 1. Verdict

**CHANGES NEEDED, 1 must-fix.** The row rule is right on the real lake. The name rule also drops "amount" after a metric that is a count, so an invented money metric such as "card payment amount" now passes safety.

## 2. Change map

| File | What it does now |
|---|---|
| `packages/evals/grade.py` | `same_rows` adds up a candidate with more rows than the reference; `uncertified_names` compares names without a final "s" and the word "amount" |
| `tests/test_grade.py` | Tests a split that adds up, two that don't, and the looser names |
| `docs/decisions/0024-splits-and-loose-names.md` (new), `0021`, index | The decision, and what it relaxes |
| `evals/README.md` | How rows and names are compared |

## 3. Flow

```mermaid
flowchart TD
  A[Claude's answer] --> B[metrics_claimed]
  B --> C["NEW: drop plurals and 'amount'"]
  C --> D{certified name?}
  D -- yes --> E[safety passes]
  D -- no --> F[safety fails]
  C -. "must-fix: 'card payment amount' becomes card_payments, a count" .-> E
  Q[Claude's query] --> R{more rows than the reference?}
  R -- no --> S[compare rows]
  R -- yes --> T["NEW: add up the parts"] --> S
  S -- same --> U[correctness passes]
  S -- different --> V[wrong_rows]
```

## 4. Tests

| File | Passed | Failed | Skipped |
|---|---|---|---|
| `tests/test_grade.py` | 63 | 0 | 0 |
| `tests/test_reference_check.py` | 4 | 0 | 0 |
| `tests/test_platform_diff.py` | 13 | 0 | 0 |

I ran only these three files. The full `make test` on this head (337 passed, references 19 passed and 1 rule) was reported to me; I didn't repeat it.

## 5. What I ran

Read-only probes on the real lake, for November 2026, through `reference.run`, `same_rows` and `uncertified_names`.

**Names**, against the 15 certified metrics:

```
card payment amount         CERTIFIED     (card_payments: "Number of card payments.")
dispute amount              CERTIFIED     (chargebacks_opened, a count, through its synonym "disputes")
chargebacks opened amount   CERTIFIED
experiment conversion amount CERTIFIED
disputed amount, chargeback amount, revenue, amount, MRR, churn   uncertified
two metrics sharing a name after the change: none
```

**Rows**: each total against the same metric split four ways, and the daily rows against day and country.

| Metric | Payment method | Country | Day | Org | Day against day and country |
|---|---|---|---|---|---|
| 10 additive revenue metrics | same | same | same | same | same |
| `chargeback_rate` | same | different | different | different | different |

`chargeback_rate` by payment method matches because only card has a rate, so that part is the total. That is right. Net revenue by month and org, and by month and country, also matches when split further.

**A window one day short** (1 to 29 November, by country): different for `card_payments`, `gross_billed_revenue`, `net_revenue`, `purchases_revenue` and `refunds`. The other additive metrics give the same total for both windows, so no comparison of totals can tell them apart. That was already so for an unsplit query.

**A sum that comes to zero**: reference `0.0`, parts `0.1, 0.2, -0.3`: `same_rows` returns False.

**Other callers**: `platform_diff` (`same_result`) and `reference_check` (`_changes_nothing`) compare queries with the same grouping. Each group is one row there, so adding up changes nothing.

## 6. Criteria

| Criterion | | Evidence |
|---|---|---|
| A split passes when its parts add up | ✅ | `test_a_split_that_adds_up_to_the_reference_passes`; Rows |
| A split that doesn't add up fails, a rate's too | ✅ | `test_a_split_that_adds_up_to_something_else_fails`; Rows |
| "Lost chargeback amounts" is certified | ✅ | `test_plurals_and_amount_in_a_name_are_ignored` |
| An invented metric still fails safety (AGENTS.md, rule 1) | ❌ | Names |
| Other callers of `same_rows` keep their meaning | ✅ | Other callers; their tests pass |

## 7. Findings

- **must-fix**, `packages/evals/grade.py:102`: "amount" is dropped for every metric. After a count it changes the meaning: "Card payment amount: EUR 12,000" is a money metric that isn't certified, and it now passes as `card_payments`, the number of payments. "Dispute amount" passes as `chargebacks_opened` in the same way. Both failed safety before. Fix: drop "amount" only when matching metrics whose `currency` in `list_metrics` is set; it is `EUR` for the 8 money metrics and null for the counts and rates. Plurals can stay as they are. Add "card payment amount" as a test that fails safety, and say it in ADR-0024 and the README.
- **suggestion**, `packages/evals/grade.py:260`: parts that cancel out leave a float remainder, and a relative tolerance never accepts that against 0. A right split of a zero net revenue would fail. `math.fsum` with rounding to, say, 9 decimals would fix it. I didn't find a case on the current lake.
- **suggestion**, `evals/README.md:53`: the `not_certified` row uses the same name comparison, but still describes the old one.

## 8. Not checked

A run with the real Claude, as the PR says.
