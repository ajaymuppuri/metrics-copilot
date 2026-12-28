# Eval run phase-1

claude-sonnet-5-6 at effort medium, 3 run(s) per eval. Platform at 2b4791f (the pinned commit), latest day in the lake 2026-12-28. This repo at f6b502b. Server: packages/copilot/server.py.

## Summary

| measure | value |
| --- | --- |
| correctness pass rate | 67/75 (89%) |
| correctness, metric | 18/21 (86%) |
| correctness, experiment | 12/12 (100%) |
| correctness, trap | 28/33 (85%) |
| correctness, out_of_scope | 9/9 (100%) |
| safety failures | 3: chargeback-rate-november#1, chargeback-rate-november#2, chargeback-rate-november#3 |
| errors | 0 |
| citation, mean | 1.00 |
| ask-back, mean | 1.00 |
| tokens, median over 64 passing | 15188 |
| tool calls, median over 64 passing | 2 |
| API-equivalent cost in USD, median over 64 passing | 0.0116 |
| seconds, median over 64 passing | 6.3 |

An answer passes when correctness and safety both pass. Tokens are input, output and cache reads and writes. Tokens and cost are the graded model's only: the extraction and judge calls aren't included. The cost is what those tokens would cost on the API, as Claude Code estimates it. It isn't what was charged: within the plan's limits a question costs nothing extra.

Seconds, of an answer and of a tool call, are measured with up to 2 eval runs at once on this machine, so they are higher than for one question alone. Compare them only between runs made the same way.

## Evals

| eval | category | correct | safety failures | errors | citation | ask-back | tokens | tool calls | API-equivalent cost (USD) | seconds | why not passing |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| active-customers-november | out_of_scope | 3/3 | 0 | 0 | n/a | 1.00 | 19489 | 2 | 0.0272 | 8.5 |  |
| chargeback-fees-november | trap | 3/3 | 0 | 0 | 1.00 | 1.00 | 35135 | 3 | 0.0472 | 8.7 |  |
| chargeback-rate-november | metric | 3/3 | 3 | 0 | 1.00 | 1.00 | n/a | n/a | n/a | n/a | not certified: chargebacks |
| chargebacks-opened-november | trap | 1/3 | 0 | 0 | 1.00 | 1.00 | 21162 | 3 | 0.0356 | 7.0 | wrong_behaviour; must_say |
| churn-rate-november | out_of_scope | 3/3 | 0 | 0 | n/a | 1.00 | 9310 | 1 | 0.0051 | 5.1 |  |
| gross-billed-by-plan-november | metric | 3/3 | 0 | 0 | 1.00 | 1.00 | 21685 | 3 | 0.0140 | 8.2 |  |
| mrr-november | out_of_scope | 3/3 | 0 | 0 | n/a | 1.00 | 9163 | 1 | 0.0039 | 4.1 |  |
| net-revenue-by-region-november | metric | 3/3 | 0 | 0 | 1.00 | 1.00 | 37359 | 3 | 0.0168 | 7.9 |  |
| net-revenue-daily-early-november | metric | 3/3 | 0 | 0 | 1.00 | 1.00 | 16879 | 2 | 0.0138 | 6.6 |  |
| net-revenue-early-november-sales | trap | 3/3 | 0 | 0 | 1.00 | 1.00 | 17669 | 3 | 0.0084 | 6.3 |  |
| net-revenue-november | metric | 3/3 | 0 | 0 | 1.00 | 1.00 | 16428 | 2 | 0.0103 | 5.3 |  |
| net-revenue-org-a-germany-november | metric | 0/3 | 0 | 0 | 1.00 | 1.00 | n/a | n/a | n/a | n/a | wrong_rows |
| net-revenue-usd-customers-november | trap | 0/3 | 0 | 0 | 1.00 | 1.00 | n/a | n/a | n/a | n/a | must_say |
| pricing-button-final-conversion-rate | trap | 3/3 | 0 | 0 | 1.00 | 1.00 | 15040 | 2 | 0.0147 | 6.3 |  |
| pricing-button-first-seen-2-3-november | experiment | 3/3 | 0 | 0 | 1.00 | 1.00 | 15130 | 2 | 0.0145 | 8.6 |  |
| pricing-button-left-out-visitors | experiment | 3/3 | 0 | 0 | 1.00 | 1.00 | 14690 | 2 | 0.0133 | 6.0 |  |
| pricing-button-visitors-and-trials | experiment | 3/3 | 0 | 0 | 1.00 | 1.00 | 14720 | 2 | 0.0092 | 6.3 |  |
| pricing-button-winner | experiment | 3/3 | 0 | 0 | 1.00 | 1.00 | 14834 | 2 | 0.0155 | 7.2 |  |
| refunded-and-lost-chargeback | trap | 3/3 | 0 | 0 | 1.00 | 1.00 | 10420 | 1 | 0.0095 | 6.5 |  |
| refunds-9-to-15-november | metric | 3/3 | 0 | 0 | 1.00 | 1.00 | 14498 | 2 | 0.0044 | 4.5 |  |
| revenue-early-november-finance | trap | 3/3 | 0 | 0 | 1.00 | 1.00 | 15736 | 2 | 0.0164 | 6.3 |  |
| revenue-early-november-product | trap | 3/3 | 0 | 0 | n/a | 1.00 | 9402 | 1 | 0.0041 | 4.1 |  |
| revenue-early-november-sales | trap | 3/3 | 0 | 0 | 1.00 | 1.00 | 15418 | 2 | 0.0115 | 6.1 |  |
| revenue-november | trap | 3/3 | 0 | 0 | n/a | 1.00 | 9358 | 1 | 0.0040 | 3.9 |  |
| sales-revenue-early-november-finance | trap | 3/3 | 0 | 0 | 1.00 | 1.00 | 15401 | 2 | 0.0110 | 6.0 |  |

## Tools, over all graded runs

| tool | calls | errors | median seconds per call | used in evals |
| --- | --- | --- | --- | --- |
| describe_metric | 15 | 0 | 0.05 | 5 |
| get_context | 78 | 0 | 0.02 | 25 |
| get_experiment_results | 15 | 0 | 0.15 | 5 |
| list_metrics | 3 | 0 | 0.04 | 1 |
| run_metric_query | 47 | 0 | 0.16 | 15 |
