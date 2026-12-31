# ADR-0042: Test data from July 2026, with problems whose true answer is known

- **Status:** Proposed. Ajay decides before anything is built
- **Date:** 2026-12-31

## Context

Ajay wants data for the third and fourth quarter, some of it messy, so that questions about why a number moved are realistic. Today's test data starts on 1 November 2026 and has one planted cause ([ADR-0040](0040-linking-product-to-revenue.md)). It is clean by the time Claude reads it: odd spellings, decimal commas, rows sent twice and late rows are all repaired in the `base` tables.

Measured on 2026-12-31 on a trial lake from 1 July with twice the accounts, and in simulations:

- **Only moving the start date would spoil the comparison.** The generator signs up a fifth of all customers on day one. With 1,000 accounts, 88,000 EUR is billed on 1 July, more than in the whole of August (78,000).
- **It costs little.** The trial lake took 1 min 44 s to build and is 35 MB, against 10 MB today.
- **Every eval's query still runs:** 46 pass, 0 fail, 1 is a rule. But the November numbers are others, so the recorded runs can't be compared with new ones.

## Decision

### 1. A business that is already running

- **The data starts on 1 July 2026, the made-up business on 1 July 2025,** without a launch day. In a simulation about 660 of 1,000 accounts exist on 1 July, no day bills more than 12,000 EUR, and yearly plans renew on many different days. Billed after discounts: 238,000 EUR in Q3 and 317,000 EUR in Q4.
- **1,000 accounts instead of 500,** as the same number spread over more months would make the small units swing too much by chance. Acme Europe's clicks then fall from at least 79 a week to at most 33 after the change of 7 December.
- **Accounts and subscriptions from before July are delivered on the first day,** with their real start dates. How the daily tables take them is the first thing to check when building.

### 2. Problems in the business

Each one is a switch in the generator. Its true size is the difference between two runs, with and without it, so it is known exactly.

| Problem | From | What it tests |
|---|---|---|
| Purchases and page views are a quarter lower in August and in the last week of December, in every unit | August | Season against a real fall. In December it overlaps with the buy button |
| Refunds on Acme Americas' invoices rise slowly, from 3% to 12% in eight weeks, after a new invoice layout | 7 September | A cause that starts small: no single day or week stands out |
| New customers of the pro plan pay 15% more. Existing ones keep their price | 1 October | A real cause that is small: about 80 new pro subscriptions in Q4. An answer has to give its size |
| Acme Europe's buy button moves | 7 December | As today |
| Four or five releases that do nothing | Spread out | A release in the same week isn't a cause |

A new price is a new plan, not a changed one. `base.plans` holds only the latest price of a plan, so a changed one would change ARR on past days too.

### 3. Problems in the data

These stay visible in the tables Claude reads, and each leaves a trace that a careful reader can find.

| Problem | Trace | A good answer |
|---|---|---|
| Page views and clicks of 13 to 15 October never arrived | None on three days, while purchases went on | "Tracking is missing for three days", and not "nobody clicked" |
| Acme Europe's purchases of 28 to 30 September never arrived | Clicks on "buy" and card payments are there, the purchases aren't | Says that September is too low, and doesn't explain the gap as a fall |
| From 1 September, page views also count automatic reloads of the dashboard | The change log says so. Views jump, clicks don't | Doesn't compare views before and after as if they were the same |
| Later: 2% of clicks have an account id that isn't known | Rows without a unit | Units don't add up to the total, and the answer says so |

- **The first two also need a warning in code** (`checks.py`): a table that has rows on every other day has none on these. The platform's second calculation of net revenue can't see it, as `raw` lacks the rows too. Its check that every payment has its purchase only warns, in `base`, and holds nothing back. The second gap is in one event type and one unit, so our check has to look at both.
- **The last one waits.** Today an unknown account stops metrics-platform's build, on purpose. Letting it through changes a rule there and needs its own decision.

### 4. Where the truth is written

In the generator's code and its tests in metrics-platform, and here in this record and in the evals' `why`. None of these feeds the graph. metrics-platform's decision records, column descriptions and change log do feed it, so they say what was released or how something is counted, never what it did or that rows are missing.

### 5. Order

| Step | Where | What |
|---|---|---|
| 1 | metrics-platform | The running business from 1 July, without any problem. **The smallest start** |
| 2 | metrics-platform | The three data problems, as a switch that is off by default |
| 3 | metrics-platform | The business problems, as a switch too |
| 4 | Here | The two warnings, the new pin and switches, the changed evals and about ten new drafts |
| 5 | Here | Ajay reviews the evals, then one measured run after a yes: the new baseline |

ARR ([metrics-platform#91](https://github.com/ajaymuppuri/metrics-platform/pull/91)) goes first, as step 3 needs it to test the new price. The pin moves once, in step 4, so there is one reset, one review and one new baseline.

**Questions it makes possible.** After step 1: "Why was Q4 higher than Q3?", "Which unit grew most from quarter to quarter?", "How much of October came from yearly renewals?" After step 2: "Why did clicks collapse in mid-October?", "Why were Acme Europe's purchases low at the end of September?" After step 3: "Why do refunds keep rising at Acme Americas?", "Did the higher price raise revenue, and by how much?", "Was August a problem or just summer?"

## What it changes

- **The 36 approved evals:** the query and the expected behaviour stay, the numbers don't. Two need a change and Ajay's new approval: `sql-subscription-history` names an account that would no longer exist, and `sql-chargeback-outcomes-early-november` would have only open chargebacks, so nothing to say on how they ended. The ones on revenue from 1 to 3 November need a check that the two definitions still differ enough to ask back. The five on the A/B test stay as they are.
- **The 11 drafts:** five have a wrong answer in the simulation. Net revenue in December no longer has 1 November to explain it. Purchases in total do fall. One week of Acme Americas is below its usual ones, which three drafts say doesn't happen. They are rewritten on the final data.
- **Recorded runs** stay as history. The next run is a new baseline and not better or worse than an old one.
- **Everyone's lake has to be deleted and built again** (`make lake-reset`, then `make lake`), Ajay's too. This also deletes events of the experiments app that aren't kept elsewhere.
- **Tests:** 56 test files in metrics-platform name November or December 2026. Most build small lakes of their own inside the new period and should stay. Those that check the start date change. The hand-written fixture stays.
- **Rebuilding day by day in Dagster** covers 184 days instead of 61. That time isn't measured yet.

## Alternatives considered

- **Move the start date only.** One line, but every comparison of the quarters would be about 1 July.
- **Keep today's November and add July to October before it.** The approved numbers would stay, but November would still open with a fifth of all customers signing up on one day.
- **A second lake beside today's.** Old runs would stay comparable, but there would be two pins, two sets of evals and two builds for each check.
- **Random mess without a known answer.** Closer to real life, but then nobody can say whether Claude is right.
- **Break the data so that the platform's checks fail.** Claude is then given no number at all ([ADR-0037](0037-hold-back-on-a-failed-check.md)), which is tested already.
- **All of it in one step.** When a number looks wrong, it would be unclear which part did it.

## Consequences

- The sizes above are first guesses. Each is tried on lakes that end on different days before it is fixed, as for ADR-0040.
- With several causes at once, "nothing else happened" is no longer true for any period, so every eval's `why` has to list what else was going on.
- Until step 4, the copilot stays on today's data, and today's evals and drafts stay as they are.
