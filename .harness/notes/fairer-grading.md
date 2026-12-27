# Notes: fairer grading (PR #74)

## Round 1: reviewer

- The row rule holds on the real lake for all 10 additive revenue metrics.
- Dropping "amount" lets a money metric pass as a count ("card payment amount" as `card_payments`). `list_metrics` gives a `currency` that tells them apart.

## Round 2: reviewer

- Round 1's three points are fixed. On the real metric list, a count called an amount fails safety and the 8 money metrics may be called amounts.

## Round 3: reviewer

- Only a merge and a new ADR number: nothing surprising. `main` had taken 0024 while this PR was open.
