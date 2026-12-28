# ADR-0025: Grading accepts a metric split further, and looser forms of its name

- **Status:** Accepted; relaxed further by [ADR-0031](0031-short-names-and-splits-for-a-filter.md)
- **Date:** 2026-12-27

## Context

In the first run with the real Claude, two evals on Ajay's Mac, a right answer failed both gates. Asked for the chargeback fees of November 2026, Claude queried them by payment method, gave the right total and cited the metric. Correctness failed it because it had three rows where the reference has one. Safety failed it because it wrote "Lost chargeback amounts", which isn't word for word the label "Lost chargebacks" ([ADR-0021](0021-comparing-rows-and-metric-names.md)).

## Decision

- **A query split further than the reference passes when its parts add up to the reference's values.** Rows that agree on all of the reference's columns are added up before the comparison. The filter and the dates still have to be right, or the sums differ. The judge still checks that the answer gives the right total.
- **Metric names are compared without plurals, and a metric in money may also be called an amount.** "Lost chargeback amounts" is `lost_chargebacks`. A count may not: "card payment amount" would be a new metric, not `card_payments`. Which metrics are in money is their `currency` in `list_metrics`.

## Alternatives considered

- **Leave the rows to the judge.** It did see that this answer was right, but then nothing in code would check the query.
- **Run Claude's query again without its extra columns.** Also works for rates and distinct counts, but takes another call to the platform for each candidate.
- **Ignore "amount" in every name.** Simpler, but an invented money metric would pass as the count it is named after.
- **Tell the extraction to leave out "amount".** Depends on a model following one more rule. This is a rule code can apply.
- **Add synonyms in metrics-platform.** It would need one for every metric and wording, for the sake of our grading.

## Consequences

- A rate split further still fails, as the parts of a rate don't add up. So does a query split by day when the reference is by month, as it doesn't have the month column.
- Other loose names, such as "money lost to chargebacks", still fail safety. The report lists the words.
