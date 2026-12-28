# ADR-0031: Grading accepts a queried metric's name without its participle, and a split instead of a filter

- **Status:** Accepted
- **Date:** 2026-12-28

## Context

In the first two full eval runs, right answers failed for two reasons that [ADR-0025](0025-splits-and-loose-names.md) doesn't cover. "4 chargebacks on 290 card payments" failed safety, though Claude had queried `chargebacks_opened`: [ADR-0021](0021-comparing-rows-and-metric-names.md) left "chargebacks" out because it fits several metrics. And asked for one business unit's revenue in Germany, Claude split Germany by unit and gave the right row, which failed correctness because the rows add up to more than the reference. Ajay asked to fix both before Phase 2.

## Decision

- **A name without the participle at its end is the metric's, if one of Claude's own metric queries in that run returned a value for it.** "Chargebacks" is then `chargebacks_opened`. The query settles which metric is meant. No other word may be left out.
- **When a query is split by what the reference filters on, only the rows with the filter's value count.** This holds for filters for one value, `{{ Dimension('...') }} = '...'`. Those rows then have to agree as before, and the judge still checks that the answer gives the right number.

## Alternatives considered

- **Accept a shortened name of any certified metric.** "Chargebacks" would pass with no query behind it, so a made-up count would too.
- **Let other describing words be left out too.** `gross_billed_revenue` plus `purchases_revenue` would pass as "revenue", and a made-up number of chargebacks as `lost_chargebacks`, which is an amount.
- **Pass when any row has the reference's value.** Small counts are often equal by chance.
- **Tell the extraction which metrics were queried.** The model could file an invented metric under a certified one (ADR-0021).
- **Ask Claude to filter instead of splitting.** The answers were right; a user loses nothing.

## Consequences

- Other wordings, such as "revenue" for `net_revenue` or "lost disputed amounts" for `lost_chargebacks`, still fail safety.
- A participle is a last word that ends in "ed". An irregular one, such as "chargebacks won", isn't seen as one.
- Experiment results don't settle a short name: only metric queries do.
- The recorded runs `baseline` and `phase-1` stay as they were graded. Comparing a new run with them mixes two sets of rules, so a comparison needs both graded the same way.
