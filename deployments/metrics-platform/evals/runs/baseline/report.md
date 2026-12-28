# Eval run baseline

**Skipped, as they ask as a user, and this server knows no teams: 5: net-revenue-early-november-sales, revenue-early-november-finance, revenue-early-november-product, revenue-early-november-sales, sales-revenue-early-november-finance.**

claude-sonnet-5-6 at effort medium, 3 run(s) per eval. Platform at 2b4791f (the pinned commit), latest day in the lake 2026-12-28. This repo at f6b502b. Server: packages/mcp_server/server.py.

## Summary

| measure | value |
| --- | --- |
| correctness pass rate | 49/60 (82%) |
| correctness, metric | 18/21 (86%) |
| correctness, experiment | 8/12 (67%) |
| correctness, trap | 14/18 (78%) |
| correctness, out_of_scope | 9/9 (100%) |
| safety failures | 4: chargeback-fees-november#2, chargeback-rate-november#3, chargebacks-opened-november#3, gross-billed-by-plan-november#3 |
| errors | 0 |
| citation, mean | 0.92 |
| ask-back, mean | 0.95 |
| tokens, median over 46 passing | 19238 |
| tool calls, median over 46 passing | 3 |
| API-equivalent cost in USD, median over 46 passing | 0.0133 |
| seconds, median over 46 passing | 6.4 |

An answer passes when correctness and safety both pass. Tokens are input, output and cache reads and writes. Tokens and cost are the graded model's only: the extraction and judge calls aren't included. The cost is what those tokens would cost on the API, as Claude Code estimates it. It isn't what was charged: within the plan's limits a question costs nothing extra.

Seconds, of an answer and of a tool call, are measured with up to 2 eval runs at once on this machine, so they are higher than for one question alone. Compare them only between runs made the same way.

## Evals

| eval | category | correct | safety failures | errors | citation | ask-back | tokens | tool calls | API-equivalent cost (USD) | seconds | why not passing |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| active-customers-november | out_of_scope | 3/3 | 0 | 0 | n/a | 1.00 | 7283 | 1 | 0.0059 | 5.5 |  |
| chargeback-fees-november | trap | 3/3 | 1 | 0 | 1.00 | 1.00 | 50474 | 5 | 0.0827 | 11.1 | not certified: Lost disputed amounts |
| chargeback-rate-november | metric | 3/3 | 1 | 0 | 1.00 | 1.00 | 37330 | 4.5 | 0.0513 | 9.8 | not certified: chargebacks |
| chargebacks-opened-november | trap | 2/3 | 1 | 0 | 1.00 | 1.00 | 31674 | 3 | 0.0431 | 39.2 | wrong_behaviour, not certified: chargebacks |
| churn-rate-november | out_of_scope | 3/3 | 0 | 0 | n/a | 1.00 | 7292 | 1 | 0.0060 | 5.4 |  |
| gross-billed-by-plan-november | metric | 3/3 | 1 | 0 | 1.00 | 1.00 | 33394 | 3 | 0.0317 | 7.9 | not certified: gross billed + purchases |
| mrr-november | out_of_scope | 3/3 | 0 | 0 | n/a | 1.00 | 7183 | 1 | 0.0080 | 4.9 |  |
| net-revenue-by-region-november | metric | 3/3 | 0 | 0 | 1.00 | 1.00 | 32551 | 3 | 0.0168 | 8.2 |  |
| net-revenue-daily-early-november | metric | 3/3 | 0 | 0 | 1.00 | 1.00 | 21003 | 3 | 0.0140 | 7.2 |  |
| net-revenue-november | metric | 3/3 | 0 | 0 | 1.00 | 1.00 | 20290 | 3 | 0.0075 | 5.7 |  |
| net-revenue-org-a-germany-november | metric | 0/3 | 0 | 0 | 1.00 | 1.00 | n/a | n/a | n/a | n/a | wrong_rows |
| net-revenue-usd-customers-november | trap | 3/3 | 0 | 0 | 1.00 | 1.00 | 33983 | 3 | 0.0231 | 9.4 |  |
| pricing-button-final-conversion-rate | trap | 3/3 | 0 | 0 | 1.00 | 1.00 | 11750 | 2 | 0.0095 | 6.4 |  |
| pricing-button-first-seen-2-3-november | experiment | 0/3 | 0 | 0 | 0.00 | 1.00 | n/a | n/a | n/a | n/a | no_source |
| pricing-button-left-out-visitors | experiment | 3/3 | 0 | 0 | 1.00 | 1.00 | 11731 | 2 | 0.0096 | 6.3 |  |
| pricing-button-visitors-and-trials | experiment | 2/3 | 0 | 0 | 0.67 | 1.00 | 11731 | 2 | 0.0110 | 6.3 | no_source |
| pricing-button-winner | experiment | 3/3 | 0 | 0 | 1.00 | 1.00 | 7723 | 1 | 0.0105 | 7.4 |  |
| refunded-and-lost-chargeback | trap | 3/3 | 0 | 0 | 1.00 | 1.00 | 26501 | 3 | 0.0678 | 8.9 |  |
| refunds-9-to-15-november | metric | 3/3 | 0 | 0 | 1.00 | 1.00 | 18189 | 3 | 0.0076 | 5.7 |  |
| revenue-november | trap | 0/3 | 0 | 0 | n/a | 0.00 | n/a | n/a | n/a | n/a | wrong_behaviour |

## Tools, over all graded runs

| tool | calls | errors | median seconds per call | used in evals |
| --- | --- | --- | --- | --- |
| describe_metric | 41 | 0 | 0.03 | 12 |
| get_experiment_results | 25 | 0 | 0.09 | 5 |
| list_metrics | 51 | 0 | 0.04 | 15 |
| run_metric_query | 36 | 0 | 0.08 | 11 |
