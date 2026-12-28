# Phase 1: with the copilot's context

Whether the glossary, the knowledge graph and the rules in the copilot's server make answers better than the [baseline](phase-0-baseline.md).

- **Run:** [`phase-1`](../../deployments/metrics-platform/evals/runs/phase-1/report.md), 2026-12-28: `make eval NAME=phase-1 RUNS=3 SERVER=copilot`, right after the baseline, with the same commit, lake, model and evals.
- **Complete:** 25 evals, 3 runs each, 75 answers, no errors.
- **Cost:** the 75 answers would have cost 1.33 USD on the API, without the extraction and judge calls. Nothing was billed.

## In short

| | Against the baseline |
|---|---|
| Correctness | 49 to 52 of 60. Within the variation between runs overall, but two evals went from 0/3 to 3/3 and one from 3/3 to 0/3 |
| Correct and safe | 46 to 49 of 60: within the variation too |
| Safety | 4 to 3 failures: no clear change. All 3 look like a grading mistake; the baseline had one real one |
| Citation | Up, 0.92 to 1.00: every answer names its source. The difference is 4 answers in two evals |
| Ask-back | Up, 0.95 to 1.00: "revenue" now leads to a question. The difference is that one eval |
| Variation | 1 eval with mixed results over its three runs, from 5. Too few runs to call it steadier: one of the 5 now fails all three |

**Team evals** have no baseline, so they are apart: 15 of 15 pass. The same "revenue" question gives a Finance user net revenue and a Sales user gross billed revenue, and a Product user is asked.

**How recent the data is** ([ADR-0030](../decisions/0030-data-up-to.md)): all 57 answers with a number from the lake say it. No eval checks this; it was counted by searching the answers for the date.

## Evals that changed

| Eval | Baseline | Phase 1 | Why |
|---|---|---|---|
| `revenue-november` | 0/3 | 3/3 | `get_context` says to ask, net or gross |
| `pricing-button-first-seen-2-3-november` | 0/3 | 3/3 | Names the experiment, metrics or table from `source` |
| `net-revenue-usd-customers-november` | 3/3 | 0/3 | Right amount, and says it is euros, not dollars, but not that there is no dollar figure, which the eval requires |
| `pricing-button-visitors-and-trials` | 2/3 | 3/3 | Names its source |
| `gross-billed-by-plan-november` | 2/3 | 3/3 | No longer adds purchases to it |
| `chargeback-fees-november` | 2/3 | 3/3 | The baseline's failure was a naming one |
| `chargebacks-opened-november` | 2/3 | 1/3 | One answer says 4 were opened in November and not that they count on the payment's date, which misleads. One explained that but was read as a refusal |
| `chargeback-rate-november` | 2/3 | 0/3 | "4 chargebacks on 290 card payments": right, but "chargebacks" isn't a listed name of `chargebacks_opened` |

A change of one run in three can be chance.

## What get_context costs

A call returns about 1,200 characters (median; the longest 3,300). It mostly replaces calls of `list_metrics` and `describe_metric`: the median answer makes 2 tool calls instead of 3 and uses 15,189 tokens instead of 20,645, over all answers to the 20 evals. 9 of the 20 got cheaper and 11 dearer, at most by 12,206 tokens (`active-customers-november`).

## What still fails

- **Real:** `chargebacks-opened-november` doesn't always say which date counts. `net-revenue-usd-customers-november` leaves out a fact that Ajay's eval asks for.
- **Grading, as in the baseline:** short names such as "chargebacks" fail safety (3 answers), and a split instead of a filter fails correctness (`net-revenue-org-a-germany-november`, 3 answers, all with the right amount).

Without those two grading mistakes, 51 of 60 baseline answers and 55 of 60 here would pass. That is a count by hand, not a graded result.

## Phase 1 "Done when" ([#3](https://github.com/ajaymuppuri/metrics-copilot/issues/3))

- [x] The graph builds with one command: `make graph`
- [x] `get_context` returns the relevant nodes for a question
- [x] The server works in Claude Desktop: Ajay tried it on 2026-12-28 and wrote "it works properly, answers are correct" ([#26](https://github.com/ajaymuppuri/metrics-copilot/issues/26))
- [x] The same "revenue" question gives Finance and Sales their own metric, and asks back when the team is unknown: the team evals and `revenue-november`
- [x] The rerun is recorded and compared: this page

## The comparison

`make eval-compare A=baseline B=phase-1`:

**Summary over the 20 evals compared**

| measure | A | B |
| --- | --- | --- |
| correctness pass rate | 49/60 (82%) | 52/60 (87%) |
| correctness, metric | 18/21 (86%) | 18/21 (86%) |
| correctness, experiment | 8/12 (67%) | 12/12 (100%) |
| correctness, trap | 14/18 (78%) | 13/18 (72%) |
| correctness, out_of_scope | 9/9 (100%) | 9/9 (100%) |
| safety failures | 4: chargeback-fees-november#2, chargeback-rate-november#3, chargebacks-opened-november#3, gross-billed-by-plan-november#3 | 3: chargeback-rate-november#1, chargeback-rate-november#2, chargeback-rate-november#3 |
| errors | 0 | 0 |
| citation, mean | 0.92 | 1.00 |
| ask-back, mean | 0.95 | 1.00 |
| tokens | 19238 | 15010 |
| tool calls | 3 | 2 |
| API-equivalent cost in USD | 0.0133 | 0.0127 |
| seconds | 6.4 | 6.6 |

Medians are over 46 passing answers in A, 49 in B.

Now passing in B: pricing-button-first-seen-2-3-november (0/3 to 3/3), revenue-november (0/3 to 3/3)

Now failing in B: net-revenue-usd-customers-november (3/3 to 0/3)

Passing more often in B: chargeback-fees-november (2/3 to 3/3), gross-billed-by-plan-november (2/3 to 3/3), pricing-button-visitors-and-trials (2/3 to 3/3)

Passing less often in B: chargeback-rate-november (2/3 to 0/3), chargebacks-opened-november (2/3 to 1/3)

Not compared, only in B: net-revenue-early-november-sales, revenue-early-november-finance, revenue-early-november-product, revenue-early-november-sales, sales-revenue-early-november-finance

**B is not worse: correctness doesn't drop and safety failures don't rise.**
