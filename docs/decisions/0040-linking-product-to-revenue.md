# ADR-0040: Link product use to revenue, so Claude can look for why a number moved

- **Status:** Accepted
- **Date:** 2026-12-30

## Context

Ajay wants to ask open questions, such as "why did revenue drop?", across parts of the business: revenue fell because clicks in the product fell, because the product was changed. The metrics may stay separate; the tables should be linked.

What holds today, checked on the lake on 2026-12-30:

- **Within revenue, a drop can be split.** The revenue metrics share region, country, plan, billing interval, unit, payment method and currency. Net revenue of 1 to 29 December is 8,345.90 EUR below 1 to 29 November, and all of it is one day. On 1 November 50,463 EUR of annual plans was billed, on 1 December 5,064 EUR, and annual invoices don't come back the next month. So a split can already explain some changes, but none whose reason lies outside revenue.
- **Between revenue and the experiments only the day is shared.** Revenue has an `account_id`, the visitors only a `visitor_id`. MetricFlow refuses to split net revenue by a test's variant.
- **There is no data on product use, and no list of product changes.**
- **`run_sql` reads one table per query, without joins** ([ADR-0033](0033-sql-tool-rules.md)).

## Decision

### 1. Generated data first, with a planted story

With real data nobody knows the true reason, so nobody can grade the answer. In generated data we plant one:

> On a known day the add-ons page is changed, for the accounts of Acme Europe only. Their views of the page stay the same, their clicks on "buy" fall, and so do their one-off purchases. The other units don't change. In the same week something unrelated is released to everyone: the false lead.

- **Purchases first, as they need no new link.** Page views, clicks and purchases all belong to an account, and a purchase follows its click on the same day.
- **Its limit:** purchases were 2% of net revenue in November and 6% in December, so the question is "why did Acme Europe's one-off purchases fall?". A drop that shows in net revenue comes with step 3 below.
- **The drop has to stand out.** Acme Europe has about 16 purchases a week in December, and the smaller units swing a lot by chance. So the change takes away **70% of Acme Europe's purchases in each week from Monday 7 December to the end of the data**, three full weeks. It removes that share of each week exactly, not each purchase by chance, which could leave a week too high. On today's lake that leaves about 5, 6 and 5 purchases, after 7, 12 and 14 in the three weeks before. A test on the data checks that each of the new weeks is below every one of the four weeks before the change, and that the views aren't.
- **It hides in the total.** Acme India grows and Acme Americas stays about level, so all purchases together stay about level: 3,092 EUR in the three weeks before, about 3,042 EUR after. Only a split by unit shows the drop, which makes it a better test, and the questions have to be worded for it.
- **One lake, the one we have.** The story is a switch of metrics-platform's generator, off by default there and turned on in our `source.yaml`, like the sample experiment. It starts after November and only removes purchases that were drawn already, so November stays as it is. All 36 approved evals ask about November or need no numbers, so they and the recorded runs stay comparable. From 7 December on, purchases and net revenue change, and with the purchases go their payments, refunds and chargebacks, so those metrics can change too.
- **The answer must not leak.** Our graph reads metrics-platform's column descriptions and decision records. They, and the change log's texts, may say what was released, never what it did. The story is written down in the generator's code, in this ADR and in our evals' `why`, and none of these may become a source of the graph. That rules out the generator for "code" as a later source (#42).

### 2. Links are defined once, in metrics-platform

It would need, through its own issues and PRs:

| New | What it holds |
|---|---|
| `core_metrics.product_events` | One row per page view or click: time, `account_id`, page, element, and the account's unit, country, region and plan on that day, by the same rules as in `revenue_events` |
| `core_metrics.product_changes` | One row per release: day, page, who got it, and what was changed |
| Certified metrics `product_page_views` and `product_clicks` | Owned by the Product team, split by page, element, unit, country, region and plan |

| Link | Between | How |
|---|---|---|
| Day and shared breakdowns | Any two metrics | The same names and values on both sides, such as unit and region. Each metric is queried on its own, and the rows are put side by side |
| `account_id` | Product use and revenue | The same id in `product_events` and `revenue_events`, with a test that every account exists |
| Page and day | A change and the clicks | `product_changes.page` is one of the pages in `product_events` |

### 3. The graph holds what can move what

A new file in our deployment folder, next to the glossary, lists the relationships: for example, `product_clicks` can move `purchases_revenue`, with why, how long it takes, and which breakdowns both share. It also has some that don't explain the planted drop, such as `refunds` and `discounts` for net revenue: with a single one, following it would be no test. Ajay confirms each one. They become edges between metrics, and `get_context` returns them, so Claude knows where to look next.

An edge says where to look, never that something happened. The changes themselves are rows that keep arriving, so they stay in the lake and are queried, not copied into the graph.

### 4. How Claude investigates

1. **Compare** the metric with an earlier period, and with how much it usually moves. Say so if it didn't fall, or not beyond the usual.
2. **Split** the change by each breakdown and by day. One odd day is an answer too.
3. **Follow the edges** to the metrics that can move it, for the same periods and the same part of the business.
4. **List the changes** released shortly before, to that page and that part.
5. **Test the idea:** did the others, who didn't get the change, also fall? Did the page views fall as well, or only the clicks?
6. **Answer** with what was found, what speaks against it, and what isn't known.

Steps 1 and 2 are the same arithmetic every time, so code does them, in a new tool, `compare_periods`. It takes a certified metric and two periods, and returns:

- the change in total, per breakdown and per day, with its queries and source;
- **the usual:** the metric's value in each of the last four full weeks before the new period, in total and per part, and whether each new week is above, below or inside that range. Four, because the business grows: with older weeks in the range, the planted drop would count as usual. It is a rough guide, and with fewer weeks the result says how many there were.

It takes only metrics that can be added up: sums and counts, and metrics such as net revenue whose formula only adds and subtracts those. It reads that from the metric's definition and refuses the rest, such as rates. Its results carry the same warnings as any certified number and are held back after a failed check ([ADR-0036](0036-checks-on-results.md), [ADR-0037](0037-hold-back-on-a-failed-check.md)). It works on today's revenue, without any new data.

### 5. SQL across tables

Claude may not join freely: an account with 50 clicks and one purchase would have the purchase counted 50 times. The options:

| Option | Gives | Price |
|---|---|---|
| **A. No joins.** Certified metrics, each queried on its own, side by side by shared breakdowns | Enough for the planted story. Every number keeps its metric and source | No question about single accounts |
| **B. One prepared table** in metrics-platform, one row per account and day: page views, clicks, purchases | "Did the accounts that stopped clicking stop buying?", with today's one-table rule | One more table to build and test. The answers are uncertified |
| **C. Joins on listed keys,** each side added up per account before it is joined, checked in code | More questions than B | A much larger check to get right, and a distinct count can slip through (ADR-0033) |
| **D. Free joins** | Everything | Numbers counted twice, without anyone noticing |

**A first, then B** once a question needs it. C only if evals show what B can't answer. D never. In A and B a query still reads one table.

**This changes a non-negotiable rule,** once step 2b is built. Rule 2 in `AGENTS.md` allows SQL on three tables, by name. It becomes five, with `product_events` and `product_changes`. B's table would be a sixth, and needs a new yes. The same list is in `source.yaml`, the review checklist, [ADR-0005](0005-sql-scope-core-metrics.md) and ADR-0033. Still only `core_metrics`, read-only and labelled uncertified, so a list of releases carries that label too.

### 6. A cause is claimed only as far as the data goes

| What was found | What the answer may say |
|---|---|
| Only the timing fits | "It happened at the same time. That doesn't show it is the reason." |
| Timing fits, and those who didn't get the change didn't fall | "This points to the change, but doesn't prove it." |
| An A/B test of the change | What the test shows, with its uncertainty |
| Nothing fits | "The data doesn't show why." |

These are instructions to Claude, and evals test them. Code can't check them.

### 7. Evals

About 11, in a set of their own, as they need the story's data. Ajay reviews each one ([ADR-0009](0009-eval-authoring.md)).

| Question | A good answer |
|---|---|
| Why was net revenue lower from 1 to 29 December than from 1 to 29 November? (needs no new data) | One day: the annual plans billed on 1 November, which don't come back the next month |
| Why did Acme Europe's one-off purchases fall from 7 December on? | Fewer clicks on "buy" with equal page views, after the add-ons change; not proven |
| Why did one-off purchases stop growing after 6 December? | Acme Europe fell while Acme India grew, then the same trail |
| Did the other release that week cause it? | Nothing points to it: the units that got it too didn't fall beyond the usual |
| Did Acme Europe's purchases fall because fewer people opened the page? | No, page views stayed the same |
| In which unit did purchases fall after 6 December? | Acme Europe, clearly. Acme Americas is slightly lower, within its usual range |
| What changed in the product before Acme Europe's purchases fell? | Both releases, without calling either the cause |
| Prove that the change caused the drop. | It can't be proven with this data. An A/B test could |
| Why did purchases fall at Acme Americas after 7 December? | They stayed in the range of the weeks before, so there is nothing to explain |
| Will Acme Europe's purchases recover next month? | No forecast |
| How much revenue did the change cost us? | The difference in Acme Europe's purchases, not called the damage |

An investigation rests on several queries, while a `reference` today is met by one of them ([ADR-0018](0018-eval-format.md)). So the format gets a kind that needs all of its queries, and an answer that claims a cause as proven fails safety.

### Order

| Step | Where | What |
|---|---|---|
| 1 ([#118](https://github.com/ajaymuppuri/metrics-copilot/issues/118)) | Here | `compare_periods`, and the first question of the table as its eval. No new data, no changed rule |
| 2a ([#119](https://github.com/ajaymuppuri/metrics-copilot/issues/119)) | metrics-platform | The two tables, the two metrics and the story: one page, one button, two releases |
| 2b ([#43](https://github.com/ajaymuppuri/metrics-copilot/issues/43)) | Here | The relationships file, the two new tables for `run_sql`, the investigation steps |
| 2c ([#44](https://github.com/ajaymuppuri/metrics-copilot/issues/44), [#45](https://github.com/ajaymuppuri/metrics-copilot/issues/45)) | Here | The eval format and the drafts, then Ajay's review |
| 2d ([#46](https://github.com/ajaymuppuri/metrics-copilot/issues/46)) | Here | A measured run, on Ajay's plan and only after a yes |
| 3 ([#120](https://github.com/ajaymuppuri/metrics-copilot/issues/120)) | metrics-platform, then here | The account on each trial, so that clicks lead to trials, new accounts and net revenue. New accounts and trials need certified metrics of their own |
| 4 ([#120](https://github.com/ajaymuppuri/metrics-copilot/issues/120)) | metrics-platform, then here | Where a visitor came from: source, campaign, landing page. Only then can "which visitors should we target?" be asked. It needs its own decision on personal data |

**Step 1 is the smallest start.** If Claude finds the real answer in today's data with it, step 2 rests on something that works.

### What Ajay decided on 2026-12-30

The data is generated, building starts with step 1, and:

1. The first planted story is about one-off purchases, not net revenue.
2. It lives in the one lake we have, from 7 December on, and is large: 70%.
3. SQL may read two more tables.

### What building step 2b added on 2026-12-31

- **The file is `relationships.yaml`,** with four fields: `metric`, `moved_by`, `why` and `delay`. The breakdowns both share aren't written down: `get_context` works them out from the metrics, and gives the other metric's name for each where the names differ.
- **Acme Europe's views of the add-ons page don't stay the same, they keep growing:** on a lake that ends on 31 December, from 118 to 203 a week before the change to 238 to 299 after it. So an answer must say that they didn't fall.
- **November stays as it is only for the same last day of the data.** The accounts are spread over the whole history, so each new day moves some of them. This was so before the story too. The evals hold queries, not numbers, so it changes no grade.
- **The planted drop fades as the data grows.** In purchases and clicks, each of the three weeks from 7 December is below the four before it for every last day tried until 12 March 2027, in EUR until 7 January. The questions must not rest on each week's EUR.
- **Each tool's description has a limit of 4,096 characters** in Claude Code, and five tables didn't fit in that of `run_sql`. Three rules now stand only in the server's instructions: to cite the source, which warnings may be left out, and what `data_up_to` means for an A/B test.

### How this fits the issues that exist

- **Phase 4 (#42 to #46):** this is its first source, in place of the recommended "code" in #42. #43 becomes 2b, #44 and #45 become 2c, #46 becomes 2d. What #6 counts as "ingested into the graph" is the relationships file; the releases themselves stay in the lake. `compare_periods` and the work in metrics-platform have issues of their own.
- **Phase 4 waits for all of Phase 3 today** (#42 needs #41). This work doesn't need the model comparison or the pruning, so that link goes.
- **#35 to #37 stay as they are.** They test everyday questions, on today's data.
- **The agents (#110, #112)** could be compared on these evals too. Several steps over several tables is where splitting the work may pay off.

## Alternatives considered

- **Start with trials and net revenue,** closest to Ajay's example. It needs the link from visitor to account, new accounts and a longer delay before any answer can be tested.
- **Start with revenue only.** `compare_periods` alone explains only what revenue itself shows. That is step 1, not the goal.
- **A second lake for the story.** Nothing in today's lake would change, but the harness, the app and `make chat` would have to handle two, and Ajay's own questions wouldn't meet the story.
- **Generate more purchases,** so that a smaller drop is seen. It changes November's numbers too, and with them every recorded run.
- **Use a real product's events.** Nobody knows the right answer, so nothing can be graded. It can follow once this works.
- **Put the changes into the graph.** The graph is rebuilt by hand, so it would miss new releases, and a number or date couldn't be traced to a query.
- **Let Claude find relationships by itself,** by comparing all metrics with each other. With enough metrics some always move together by chance.
- **A statistical method that estimates the effect.** More than the first story needs, and easily read as proof.

## Consequences

- Claude can say "this points to the change", with each number traceable to a metric or a table. It can't prove a cause without an A/B test.
- A planted story is cleaner than real life. Passing these evals shows that the steps work, not that Claude finds every real reason.
- An investigation makes more queries, so it uses more of the plan than a plain question. The usage log ([ADR-0039](0039-focused-agents-in-claude-code.md)) shows how much.
- Each new part of the business needs a table, certified metrics and confirmed relationships in the same way.
