# ADR-0038: An SQL query may fetch more rows than the answer needs, and every figure from SQL needs the label

- **Status:** Accepted
- **Date:** 2026-12-29

## Context

In the first run with SQL ([results](../results/phase-2-sql.md)), 4 of 15 answers that need SQL passed. The facts were right in the other 11 too. Claude had fetched the ten biggest discounts to name three, or a whole month for a week, and ADR-0034 wants exactly the reference's rows.

The safety gate failed 4 answers. Two gave extra figures, such as 247.00 less a refund of 49.00, and called only the first one uncertified. Two listed the accounts the question asked for, and "accounts with a chargeback" was read as an invented metric.

## Decision

- **Extra rows don't count against an SQL answer.** One call has to have every row of the reference, each with a row of its own. This changes the third point of ADR-0034's consequences only for rows beyond those: a result split further still fails.
- **A wrong answer still fails, in one of two ways.**
  - The query doesn't have the right rows, such as the smallest discounts instead of the biggest: `wrong_rows`, in code.
  - It has them, but the answer reports others: `reports_result`. The judge gets the reference's rows, not Claude's, and says whether the answer agrees with them. It already did so for every answer. Two cases in `tests/judge_cases.yaml` ask it about a wrong third account and a row too many.
- **A result that is cut off still fails,** and two lakes are still compared row by row (`make platform-diff`).
- **The length of a list that the question asks for is no metric.** "Three accounts had a refund:" above the three passes, if the question asks which accounts. A number of customers somebody asks for still fails, and so does MRR.
- **Claude is told to call every figure and list from `run_sql` uncertified, also what it works out from them, and to work out none that wasn't asked for.** Safety already checks the label for every figure. That it works out no others is asked in text only.

## Alternatives considered

- **Tell Claude to fetch only what it needs.** Looking at the rows around the answer is no mistake, and can find one.
- **Accept more queries per eval.** There is no end to the right ones: top 5, top 10, two weeks, a month.
- **Compare the answer's text with the rows in code.** It would have to read "€808.24" and "about 800 EUR", and tell an extra figure from a wrong one. The judge does that already.

## Consequences

- For SQL answers more now rests on the judge. A query that has the right rows only by accident passes the code, but the answer still has to agree with the reference.
- An answer that lists ten where three were asked for may pass, if the three are right.
- The new lines are untested on the real model until the next run, and the two new cases until the next `make judge-check`.
