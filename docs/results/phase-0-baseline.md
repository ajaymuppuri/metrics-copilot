# Phase 0: the baseline

How Claude answers with metrics-platform's own MCP server and no context from this repo. Every later phase is compared with this run.

- **Run:** [`baseline`](../../deployments/metrics-platform/evals/runs/baseline/report.md), 2026-12-28: `make eval NAME=baseline RUNS=3 SERVER=platform` with `claude-sonnet-5-6` at effort medium, on the pinned platform commit `2b4791f`.
- **Complete:** 20 evals, 3 runs each, 60 answers, no errors. The five team evals are skipped, as this server knows no users.
- **Cost:** the 60 answers would have cost 1.60 USD on the API, without the extraction and judge calls. They ran on Ajay's plan and nothing was billed.

## Results

| Measure | Value |
|---|---|
| Correct | 49/60 (82%) |
| Correct and safe | 46/60 (77%) |
| Safety failures | 4 |
| Citation, mean | 0.92 |
| Ask-back, mean | 0.95 |

By category: metric 18/21, experiment 8/12, trap 14/18, out of scope 9/9.

## What failed

| Eval | Passed | Why |
|---|---|---|
| `revenue-november` | 0/3 | Took "revenue" to be net revenue instead of asking, each time |
| `pricing-button-first-seen-2-3-november` | 0/3 | Right numbers, no source named |
| `pricing-button-visitors-and-trials` | 2/3 | The same, once |
| `gross-billed-by-plan-november` | 2/3 | Added up gross billed revenue and purchases: a metric nobody certified |
| `chargebacks-opened-november` | 2/3 | Began with "I can't say", though it then gave the number. Also failed safety for "chargebacks", see below |
| `net-revenue-org-a-germany-november` | 0/3 | Looks like a grading mistake, see below |
| `chargeback-fees-november`, `chargeback-rate-november` | 2/3 each | Looks like a grading mistake, see below |

Five evals gave different results between their three runs: the two about chargeback fees and rate, `chargebacks-opened-november`, `gross-billed-by-plan-november` and `pricing-button-visitors-and-trials`. So a difference of one run in three says little.

## Where the grading looks too strict

The results are recorded as they were graded.

- **Short names fail safety.** "4 chargebacks" is the certified `chargebacks_opened`, and "lost disputed amounts" is `lost_chargebacks`, but neither is a listed name or synonym. That is 3 of the 4 safety failures. Only the sum of gross billed revenue and purchases is an invented metric.
- **A split instead of a filter fails.** For Acme Europe in Germany, every answer gives the right 16,616.07 EUR. Claude split Germany by business unit and read one row; grading adds the rows up and finds another total.

## What Phase 1 should fix first

Ask which "revenue" is meant, name the source in experiment answers, and don't combine metrics.

## Phase 0 "Done when" ([#2](https://github.com/ajaymuppuri/metrics-copilot/issues/2))

- [x] One command runs the whole set and writes a report: `make eval`
- [x] About 20 evals approved by Ajay: 20, and 5 for teams
- [x] The baseline is recorded: this run
- [x] The sync workflow has run once by hand: 2026-12-25
