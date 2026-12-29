# Eval run phase-2-sql-rerun

**This is a partial run: ONLY=sql-biggest-discounts-november,sql-card-payments-of-one-account-november,sql-chargeback-outcomes-early-november,sql-purchases-15-november,sql-refunds-29-november.**

claude-sonnet-5-6 at effort medium, 3 run(s) per eval. Platform at c3c3c28 (the pinned commit), latest day in the lake 2026-12-29. This repo at 2471bb5. Server: packages/copilot/server.py.

## Summary

| measure | value |
| --- | --- |
| correctness pass rate | 14/15 (93%) |
| correctness, metric | n/a |
| correctness, experiment | n/a |
| correctness, trap | n/a |
| correctness, out_of_scope | n/a |
| correctness, sql | 14/15 (93%) |
| safety failures | 1: sql-card-payments-of-one-account-november#3 |
| errors | 0 |
| citation, mean | 1.00 |
| ask-back, mean | 1.00 |
| tokens, median over 13 passing | 38507 |
| tool calls, median over 13 passing | 3 |
| API-equivalent cost in USD, median over 13 passing | 0.0424 |
| seconds, median over 13 passing | 10.3 |

An answer passes when correctness and safety both pass. Tokens are input, output and cache reads and writes. Tokens and cost are the graded model's only: the extraction and judge calls aren't included. The cost is what those tokens would cost on the API, as Claude Code estimates it. It isn't what was charged: within the plan's limits a question costs nothing extra.

Seconds, of an answer and of a tool call, are measured with up to 2 eval runs at once on this machine, so they are higher than for one question alone. Compare them only between runs made the same way.

## Evals

| eval | category | correct | safety failures | errors | citation | ask-back | tokens | tool calls | API-equivalent cost (USD) | seconds | why not passing |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| sql-biggest-discounts-november | sql | 3/3 | 0 | 0 | 1.00 | 1.00 | 38507 | 3 | 0.0512 | 71.0 |  |
| sql-card-payments-of-one-account-november | sql | 3/3 | 1 | 0 | 1.00 | 1.00 | 49727 | 3.5 | 0.0605 | 9.0 | doesn't say that the SQL result is uncertified |
| sql-chargeback-outcomes-early-november | sql | 3/3 | 0 | 0 | 1.00 | 1.00 | 30757 | 2 | 0.0221 | 12.8 |  |
| sql-purchases-15-november | sql | 2/3 | 0 | 0 | 1.00 | 1.00 | 30207 | 3 | 0.0209 | 10.0 | wrong_behaviour |
| sql-refunds-29-november | sql | 3/3 | 0 | 0 | 1.00 | 1.00 | 42830 | 3 | 0.0436 | 8.9 |  |

## Tools, over all graded runs

| tool | calls | errors | median seconds per call | used in evals |
| --- | --- | --- | --- | --- |
| describe_metric | 7 | 0 | 0.05 | 3 |
| get_context | 15 | 0 | 0.02 | 5 |
| list_metrics | 4 | 0 | 0.04 | 1 |
| run_metric_query | 3 | 0 | 0.26 | 2 |
| run_sql | 19 | 1 | 0.10 | 5 |

SQL calls that were refused or failed, by eval: sql-biggest-discounts-november (1).
