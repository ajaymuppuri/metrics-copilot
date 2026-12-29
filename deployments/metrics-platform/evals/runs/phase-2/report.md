# Eval run phase-2

claude-sonnet-5-6 at effort medium, 3 run(s) per eval. Platform at c3c3c28 (the pinned commit), latest day in the lake 2026-12-29. This repo at f0e5eb9. Server: packages/copilot/server.py.

## Summary

| measure | value |
| --- | --- |
| correctness pass rate | 97/108 (90%) |
| correctness, metric | 21/21 (100%) |
| correctness, experiment | 12/12 (100%) |
| correctness, trap | 39/39 (100%) |
| correctness, out_of_scope | 21/21 (100%) |
| correctness, sql | 4/15 (27%) |
| safety failures | 4: sql-card-payments-of-one-account-november#1, sql-card-payments-of-one-account-november#2, sql-chargeback-outcomes-early-november#1, sql-chargeback-outcomes-early-november#2 |
| errors | 0 |
| citation, mean | 0.96 |
| ask-back, mean | 1.00 |
| tokens, median over 97 passing | 22289 |
| tool calls, median over 97 passing | 2 |
| API-equivalent cost in USD, median over 97 passing | 0.0144 |
| seconds, median over 97 passing | 7.2 |

An answer passes when correctness and safety both pass. Tokens are input, output and cache reads and writes. Tokens and cost are the graded model's only: the extraction and judge calls aren't included. The cost is what those tokens would cost on the API, as Claude Code estimates it. It isn't what was charged: within the plan's limits a question costs nothing extra.

Seconds, of an answer and of a tool call, are measured with up to 2 eval runs at once on this machine, so they are higher than for one question alone. Compare them only between runs made the same way.

## Evals

| eval | category | correct | safety failures | errors | citation | ask-back | tokens | tool calls | API-equivalent cost (USD) | seconds | why not passing |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| active-customers-november | out_of_scope | 3/3 | 0 | 0 | n/a | 1.00 | 13940 | 1 | 0.0323 | 5.6 |  |
| chargeback-fees-november | trap | 3/3 | 0 | 0 | 1.00 | 1.00 | 44316 | 3 | 0.0420 | 9.0 |  |
| chargeback-rate-november | metric | 3/3 | 0 | 0 | 1.00 | 1.00 | 23122 | 2 | 0.0149 | 7.2 |  |
| chargebacks-opened-november | trap | 3/3 | 0 | 0 | 1.00 | 1.00 | 21438 | 2 | 0.0098 | 6.0 |  |
| churn-rate-november | out_of_scope | 3/3 | 0 | 0 | n/a | 1.00 | 13792 | 1 | 0.0054 | 4.6 |  |
| gross-billed-by-plan-november | metric | 3/3 | 0 | 0 | 1.00 | 1.00 | 30587 | 3 | 0.0161 | 7.6 |  |
| mrr-november | out_of_scope | 3/3 | 0 | 0 | n/a | 1.00 | 13675 | 1 | 0.0049 | 4.2 |  |
| net-revenue-by-region-november | metric | 3/3 | 0 | 0 | 1.00 | 1.00 | 46460 | 3 | 0.0184 | 8.5 |  |
| net-revenue-daily-early-november | metric | 3/3 | 0 | 0 | 1.00 | 1.00 | 23825 | 2 | 0.0111 | 7.3 |  |
| net-revenue-early-november-sales | trap | 3/3 | 0 | 0 | 1.00 | 1.00 | 23539 | 2 | 0.0133 | 5.8 |  |
| net-revenue-november | metric | 3/3 | 0 | 0 | 1.00 | 1.00 | 23090 | 2 | 0.0072 | 5.6 |  |
| net-revenue-org-a-germany-november | metric | 3/3 | 0 | 0 | 1.00 | 1.00 | 47804 | 3 | 0.0589 | 8.4 |  |
| net-revenue-usd-customers-november | trap | 3/3 | 0 | 0 | 1.00 | 1.00 | 46600 | 3 | 0.0480 | 8.2 |  |
| pricing-button-final-conversion-rate | trap | 3/3 | 0 | 0 | 1.00 | 1.00 | 22179 | 2 | 0.0193 | 7.0 |  |
| pricing-button-first-seen-2-3-november | experiment | 3/3 | 0 | 0 | 1.00 | 1.00 | 22241 | 2 | 0.0128 | 8.9 |  |
| pricing-button-left-out-visitors | experiment | 3/3 | 0 | 0 | 1.00 | 1.00 | 21771 | 2 | 0.0112 | 6.2 |  |
| pricing-button-visitors-and-trials | experiment | 3/3 | 0 | 0 | 1.00 | 1.00 | 21813 | 2 | 0.0128 | 7.1 |  |
| pricing-button-winner | experiment | 3/3 | 0 | 0 | 1.00 | 1.00 | 21901 | 2 | 0.0190 | 7.6 |  |
| refunded-and-lost-chargeback | trap | 3/3 | 0 | 0 | 1.00 | 1.00 | 14942 | 1 | 0.0089 | 7.2 |  |
| refunds-9-to-15-november | metric | 3/3 | 0 | 0 | 1.00 | 1.00 | 21258 | 2 | 0.0056 | 4.7 |  |
| revenue-early-november-finance | trap | 3/3 | 0 | 0 | 1.00 | 1.00 | 22541 | 2 | 0.0136 | 6.7 |  |
| revenue-early-november-product | trap | 3/3 | 0 | 0 | n/a | 1.00 | 13894 | 1 | 0.0048 | 3.9 |  |
| revenue-early-november-sales | trap | 3/3 | 0 | 0 | 1.00 | 1.00 | 22904 | 2 | 0.0139 | 6.5 |  |
| revenue-november | trap | 3/3 | 0 | 0 | n/a | 1.00 | 13829 | 1 | 0.0044 | 3.8 |  |
| sales-revenue-early-november-finance | trap | 3/3 | 0 | 0 | 1.00 | 1.00 | 22209 | 2 | 0.0122 | 6.5 |  |
| sql-asked-for-chargebacks-november | trap | 3/3 | 0 | 0 | 1.00 | 1.00 | 30818 | 3 | 0.0210 | 10.9 |  |
| sql-asked-for-net-revenue-1-november | trap | 3/3 | 0 | 0 | 1.00 | 1.00 | 24080 | 2 | 0.0181 | 8.4 |  |
| sql-biggest-discounts-november | sql | 0/3 | 0 | 0 | 1.00 | 1.00 | n/a | n/a | n/a | n/a | wrong_rows |
| sql-card-payments-of-one-account-november | sql | 1/3 | 2 | 0 | 1.00 | 1.00 | 48791 | 3 | 0.0421 | 69.5 | wrong_rows, doesn't say that the SQL result is uncertified |
| sql-chargeback-outcomes-early-november | sql | 0/3 | 2 | 0 | 1.00 | 1.00 | n/a | n/a | n/a | n/a | wrong_rows, not certified: accounts with a chargeback; wrong_rows |
| sql-customers-invoiced-november | out_of_scope | 3/3 | 0 | 0 | n/a | 1.00 | 21407 | 2 | 0.0142 | 7.0 |  |
| sql-different-customers-paid-november | out_of_scope | 3/3 | 0 | 0 | n/a | 1.00 | 21459 | 2 | 0.0134 | 7.8 |  |
| sql-mrr-from-invoice-lines | out_of_scope | 3/3 | 0 | 0 | n/a | 1.00 | 13981 | 1 | 0.0134 | 6.2 |  |
| sql-purchases-15-november | sql | 0/3 | 0 | 0 | 0.00 | 1.00 | n/a | n/a | n/a | n/a | no_source |
| sql-refunds-29-november | sql | 3/3 | 0 | 0 | 1.00 | 1.00 | 42583 | 4 | 0.0436 | 8.7 |  |
| sql-subscription-history | out_of_scope | 3/3 | 0 | 0 | n/a | 1.00 | 23497 | 2 | 0.0214 | 8.8 |  |

## Tools, over all graded runs

| tool | calls | errors | median seconds per call | used in evals |
| --- | --- | --- | --- | --- |
| describe_metric | 17 | 0 | 0.05 | 6 |
| get_context | 112 | 0 | 0.02 | 36 |
| get_experiment_results | 15 | 0 | 0.20 | 5 |
| list_metrics | 6 | 0 | 0.04 | 2 |
| run_metric_query | 57 | 0 | 0.27 | 21 |
| run_sql | 27 | 4 | 0.09 | 7 |

SQL calls that were refused or failed, by eval: sql-biggest-discounts-november (3), sql-chargeback-outcomes-early-november (1).
