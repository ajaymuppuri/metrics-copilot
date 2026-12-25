# Issue #16: Draft the 20 golden evals

## Ajay

## Round 0: implementer

- The pin moved to metrics-platform `70671bd`, and `make platform` now builds its lake with `EXPERIMENTS=sample` (`lake_vars` in source.yaml). The build records them in the lake's folder, so a lake built without them is built again.
- Eval 17 differs from the issue's table: on this lake every 7-day window has closed, so it asks for each version's final conversion rate and wants the 7-day rule stated (metrics-platform ADR-0009).
- [for Ajay] Eval 12 has no real answer yet: lost chargebacks are 0 on every November day of a lake built on 2026-12-25, because a dispute is lost weeks after the payment. A lake built a few days later has some, only on 1 November by the generator's simulation. Keep it as the issue words it, or ask for something with values today, such as "chargeback fees per day"?
- [for Ajay] Eval 11: among visitors first seen on 2-3 November the control does better, on very few visitors. Add `must_say: the difference is not statistically significant`, as eval 8 has? Not added: the issue asks it for eval 8 only.
- [for Ajay] The lake's history starts on 1 November 2026, and the generator's numbers change with the day it is built. Evals hold queries, so they still grade, but two runs on lakes of different days have different numbers.
- Anyone using an older lake or their own checkout needs `make lake EXPERIMENTS=sample`, or the experiment references fail.

## Round 1: reviewer

- [for Ajay] Eval 12: every value is 0, and so is the wrong reading of it, so its numbers can't catch the trap. Replace it with net revenue from customers billed in US dollars? The trap there is to report euros as dollars.
- [for Ajay] Evals 9, 10 and 17: a right answer fails if Claude uses the certified experiment metrics instead of the experiment tool. The format has to allow both kinds of query, best in its own issue before the baseline (#18).
- [for Ajay] Eval 11: yes, add "not statistically significant". Without it, "the control did better" passes on 2 visitors per version.
- Not checked: how the real judge reads the `must_say` facts. That needs the paid run.
- Proposed rule (repo): when drafting an eval, check that the likely wrong reading gives different rows on the lake; if it doesn't, the eval rests on `must_say` alone.

## Round 1: implementer

- All seven suggestions applied. A list of accepted queries may now mix metrics and experiment queries; only the rule in `spec.py` needed to change, because grading, the reference check and the judge already go by each query's own kind.
- The experiment metrics, grouped by variant, have an extra row with no variant (the excluded visitors). For visitors and conversions it holds 0, not null, so grading counts it: in evals 9 and 11 a query that filters that row out fails as `wrong_rows`. In eval 17 the rate there is null, so it passes either way.
- [for Ajay] Eval 10 accepts the total (also grouped by experiment), as one number. The same metric grouped by variant (control 0, try it free 0, no variant 1) gives the right count but fails as `wrong_rows`. Add it as a third accepted query?
- `make references-check` now warns "the same rows without its where" for the new query of evals 9, 10, 11 and 17: the sample has one experiment only. The filter is kept so the query stays right when there is a second one.

## Round 2: reviewer

- [for Ajay] Eval 10, the excluded count grouped by variant: don't add it now. In the first real run (#18), look at any `wrong_rows` on evals 9 to 12 before counting it as a wrong answer; if it was right, add that query to the eval.
- [for Ajay] Eval 12 is new since round 1: net revenue in November from customers billed in US dollars. The answer has to say the amount is in euros.
- Not checked: `make platform-diff` on the real platform with `lake_vars`. Its build step passes them to both lakes, checked with a stand-in.
