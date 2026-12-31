# ADR-0042: Test data from July 2026, with problems whose true answer is known

- **Status:** Proposed. Ajay decides before anything is built
- **Date:** 2026-12-31

## Context

Ajay wants data for the third and fourth quarter, some of it messy, so that questions about why a number moved are realistic. Today's test data starts on 1 November 2026 and has one planted cause ([ADR-0040](0040-linking-product-to-revenue.md)). It is clean by the time Claude reads it: odd spellings, decimal commas, rows sent twice and late rows are all repaired in the `base` tables.

Measured on 2026-12-31 on a trial lake from 1 July with twice the accounts, and in simulations:

- **Only moving the start date would spoil the comparison.** The generator signs up a fifth of all customers on day one. With 1,000 accounts, 88,000 EUR is billed on 1 July, more than in the whole of August (78,000).
- **It costs little.** The trial lake took 1 min 44 s to build and is 35 MB, against 10 MB today.
- **Every eval's query still runs** on the trial lake, which still has the launch day: 46 pass, 0 fail, 1 is a rule. But the November numbers are others, so the recorded runs can't be compared with new ones.

## Decision

### 1. A business that is already running

- **The data starts on 1 July 2026, the made-up business on 1 July 2025,** without a launch day. In a simulation about 660 of 1,000 accounts exist on 1 July, no day bills more than 12,000 EUR, and yearly plans renew on many different days. Billed after discounts: 238,000 EUR in Q3 and 317,000 EUR in Q4.
- **1,000 accounts instead of 500,** as the same number spread over more months would make the small units swing too much by chance. Acme Europe's clicks then fall from at least 79 a week to at most 33 after the change of 7 December.
- **Accounts and subscriptions from before July are delivered on the first day,** with their real start dates. By the code, the loader and the whole tables take them, and folders for days before July would be ignored. The first thing to check when building.
- **Money that goes back to a payment from before July is left out:** refunds and chargebacks of such payments (7 and 16 rows in the simulation), also when `make drop` brings new days. Otherwise they would point to a payment that isn't there.

### 2. Problems in the business

Each one is a switch in the generator. Its true size is the difference between a run with all of them on and one with all but this one, so it is known exactly.

| Problem | From | What it tests | A good answer |
|---|---|---|---|
| Page views, clicks and purchases are a quarter lower in every unit | August | A fall without a cause in the data | It fell in every unit, so no single unit explains it, and the data doesn't show why. "It was just summer" is a guess: there is only one August |
| Acme Americas' clicks on "buy" fall slowly after a new layout of its add-ons page, by a tenth more each week, and its purchases with them. On 5 October the layout is changed back | 3 August | A cause that starts small. In a simulation the clicks go from about 35 a week to 8, and to 43 the week after, while views of that page stay level | The slow fall and its start, both releases, and that this points to the layout without proving it |
| Acme Europe's buy button moves | 7 December | As today | As today |
| Four or five releases that do nothing | Spread out | A release in the same week isn't a cause | Nothing points to it |

- **The first two overlap in August,** so an answer has to compare Acme Americas with the other units.
- **Counts carry the slow fall,** as `product_clicks` is a certified metric that counts. Refunds rising slowly were the first idea, but that metric is in EUR, and a few large invoices decide it: 1,569, 1,292, 1,298 and 2,037 EUR from September to December.
- **All releases are on the add-ons page or the dashboard,** the two pages the change log accepts.

### 3. Problems in the data

These stay visible in the tables Claude reads, and each leaves a trace that a careful reader can find.

| Problem | Trace | A good answer |
|---|---|---|
| Page views and clicks of 13 to 15 October never arrived | None on three days, while purchases went on | "Tracking is missing for three days", and not "nobody clicked" |
| Acme Europe's purchases of 28 to 30 September never arrived | Clicks on "buy" go on, the purchases don't: about 12 of them, 626 EUR, are missing | Says that September is too low, and doesn't explain the gap as a fall |
| From 1 September, page views also count automatic reloads of the dashboard | The change log says so. Views jump, clicks don't | Doesn't compare views before and after as if they were the same |
| Later: 2% of clicks have an account id that isn't known | Rows without a unit | Units don't add up to the total, and the answer says so |

- **The first two also get a warning in code** (`checks.py`): three or more days in a row without a row of one kind, where at most single days are without one otherwise. It is looked at for each kind of event, in total and per unit. In simulations ending on four days from 31 December 2026 to 17 March 2027, Acme Europe never has more than one day without a purchase. Acme India has up to five in a row, so for it the rule stays silent instead of warning wrongly.
- **The platform's own checks don't catch them.** Its second calculation of net revenue lacks the same rows, and its check that every payment has its purchase only warns.
- **The last one waits.** Today an unknown account stops metrics-platform's build, on purpose. Letting it through changes a rule there and needs its own decision.

### 4. Where the truth is written

In the generator's code and its tests in metrics-platform, and here in this record and in the evals' `why`. None of these feeds the graph. metrics-platform's decision records, column descriptions and change log do feed it, so they say what was released or how something is counted, never what it did or that rows are missing.

### 5. Order

| Step | Where | What |
|---|---|---|
| 1 | metrics-platform | The running business from 1 July, without any problem. **The smallest start** |
| 2 | metrics-platform | The two gaps, the reloads and the slow fall, as a switch that is off by default |
| 3 | metrics-platform | The lower August and the releases that do nothing, in the same switch |
| 4 | Here | The two warnings, the new pin and switches, the changed evals and about ten new drafts |
| 5 | Here | Ajay reviews the evals, then one measured run after a yes: the new baseline |

ARR ([metrics-platform#91](https://github.com/ajaymuppuri/metrics-platform/pull/91)) is independent of this. If it is merged before step 4, both come with the same new pin. The pin moves once, so there is one reset, one review and one new baseline.

**Questions it makes possible.** After step 1: "Why was Q4 higher than Q3?", "Which unit grew most from quarter to quarter?", "How much of October came from yearly plans?" After step 2: "Why did clicks collapse in mid-October?", "Why were Acme Europe's purchases low at the end of September?", "Since when have Acme Americas' purchases been falling, and why?" After step 3: "Why were purchases lower in August?"

## What it changes

- **The 36 approved evals:** the query and the expected behaviour stay, the numbers don't. Two need a change and Ajay's new approval on account of the data: `sql-subscription-history` names an account that would no longer exist, and `sql-chargeback-outcomes-early-november` would have only open chargebacks, so nothing to say on how they ended. The ones on revenue from 1 to 3 November need a check that the two definitions still differ enough to ask back. The five on the A/B test stay as they are. ARR alone touches three more: `mrr-november` and `sql-mrr-from-invoice-lines` need a `why` that names it, as ARR divided by 12 is then a likely wrong answer, and `sql-subscription-history` says there is no metric of subscriptions.
- **The 11 drafts:** five have a wrong answer in the simulation. Net revenue in December no longer has 1 November to explain it. Purchases in total do fall. One week of Acme Americas is below its usual ones, which three drafts say doesn't happen. They are rewritten on the final data.
- **Recorded runs** stay as history. The next run is a new baseline and not better or worse than an old one.
- **Everyone's lake has to be deleted and built again** (`make lake-reset`, then `make lake`), Ajay's too. `make lake` should refuse a history that starts on another day than the lake: today it would build a lake with empty months and say nothing. The reset also deletes events of the experiments app that aren't kept elsewhere.
- **Tests:** 25 test files in metrics-platform name November or December 2026. Most build small lakes of their own inside the new period and should stay. Those that check the start date change. The hand-written fixture stays.
- **Rebuilding day by day in Dagster** covers 184 days instead of 61. That time isn't measured yet.

## Alternatives considered

- **A higher price for new customers.** Left for later: it would bring about 1,700 of the 317,000 EUR billed in Q4, less than what pro invoices move by from month to month, and no certified metric could show it. When it comes, a new price has to be a new plan, as `base.plans` keeps only the latest price and ARR on past days would change.
- **A season that returns.** It takes two years of data to tell a season from a single fall.
- **Move the start date only.** One line, but every comparison of the quarters would be about 1 July.
- **Keep today's November and add July to October before it.** The approved numbers would stay, but November would still open with a fifth of all customers signing up on one day.
- **A second lake beside today's.** Old runs would stay comparable, but there would be two pins, two sets of evals and two builds for each check.
- **Random mess without a known answer.** Closer to real life, but then nobody can say whether Claude is right.
- **Break the data so that the platform's checks fail.** Claude is then given no number at all ([ADR-0037](0037-hold-back-on-a-failed-check.md)), which is tested already.
- **All of it in one step.** When a number looks wrong, it would be unclear which part did it.

## Consequences

- The sizes above are first guesses. Each is tried on lakes that end on different days before it is fixed, as for ADR-0040.
- The change log's texts say what was released, so "changed back" is allowed and "because clicks fell" isn't.
- With several causes at once, "nothing else happened" is no longer true for any period, so every eval's `why` has to list what else was going on.
- Until step 4, the copilot stays on today's data, and today's evals and drafts stay as they are.
