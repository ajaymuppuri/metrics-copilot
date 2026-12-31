# ADR-0041: An investigation is graded on all its queries, and may not call a cause proven

- **Status:** Accepted
- **Date:** 2026-12-31

## Context

Step 2c of [ADR-0040](0040-linking-product-to-revenue.md) tests answers to questions such as "why did this unit's purchases fall?". The eval format didn't fit them in three ways:

- **One matching query was enough** ([ADR-0018](0018-eval-format.md)). An investigation needs several: the metric in both periods, what moved along, and what was released.
- **`compare_periods` didn't count.** Claude is told to start with it, so a right answer had no query to grade.
- **Nothing failed an answer that calls a cause proven.** ADR-0040 allows that only for the metric's own parts and an A/B test.

## Decision

- **`all`, a new kind of reference:** two or more queries, each of which needs a match in what Claude ran. A list still means that one match is enough. The judge is told that the queries belong together.
- **A `compare_periods` result counts as the metric queries it stands for:** in each period the total, and the parts of each breakdown. A breakdown that left parts out counts as cut off.
- **A new category, `investigation`.** The model that reads the answer is asked one thing more for it: does the answer state as a fact that something outside the numbers caused the change? If so, safety fails. It is told the question and the answer only, as before.
- **Every other eval is read and judged with the same words as before,** so old and new runs still compare.
- **The questions name both periods in days.** Otherwise a right answer that picks other weeks would fail on its numbers.
- **What must be said holds for the days the lake may end on in the next weeks.** The generated data changes a little with that day. Checked on lakes ending on 26 days from 27 December 2026 to 17 March 2027: over the three weeks Acme Europe's purchases and clicks fall, its views of the add-ons page rise, Acme India's purchases rise, and no week of Acme Americas is below its usual ones. The net revenue question holds up to 25 February 2027 but not on 17 March: December without its first day is then lower than November without its first day.

The drafts are ADR-0040's 11 questions. Four are worded differently from its table, because the plain question had a wrong premise or left open whether to answer or refuse: the one on purchases in total, which don't fall, on proof, on the cost, and on the forecast.

## Alternatives considered

- **`must_say` alone, with a `rule` reference.** Only the judge would then check the numbers, and it wouldn't have the right ones.
- **Require `compare_periods`.** A right answer from plain metric queries would fail.
- **Accept any period.** The grader would have to work out which rows belong to which question.
- **Look for words such as "because" in code.** "It fell because of the annual plans of 1 November" is right, and "the release did it" has no such word.
- **A `must_say` for "not proven" alone.** An answer can say it and still call the release the cause elsewhere. The drafts have both.

## Consequences

- The net revenue question has to be read again before a lake that ends in March 2027 is graded.
- That page views didn't fall is checked only by the judge in the main question, as looking at all pages and at the add-ons page are both right there. The question about page views has the query.
- An answer that gets its numbers from one long weekly query over both periods fails, as no part of it is one of the periods. If that happens in the measured run (#46), the grader is changed and not the answer. It has been since [ADR-0043](0043-missing-days-and-changed-counts.md).
- Whether a cause was called proven is a model's reading, so a wrong reading can fail a right answer. The first runs are read by hand.
- The new lines for the judge aren't tested with the real one yet: `make judge-check` has two new cases, and needs Ajay's go.
