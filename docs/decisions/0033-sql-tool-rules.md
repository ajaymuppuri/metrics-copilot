# ADR-0033: The SQL tool may add up and average, but not count distinct values

- **Status:** Accepted
- **Date:** 2026-12-28

## Context

ADR-0004 bans invented metrics, and ADR-0005 allows SQL on three tables for other questions. What may a query on them calculate? Adding up answers many fair questions that no certified metric covers, such as what one account paid. But `sum(amount_eur)` with a filter can also pass for MRR, and `count(DISTINCT account_id)` for "active customers".

Refusing `count(DISTINCT ...)` alone doesn't stop a distinct count. On a local lake, `count(*)` over a subquery with `SELECT DISTINCT`, `GROUP BY` or `UNION`, and `count(*)` with `NOT EXISTS`, all gave the same 500 accounts.

## Decision

Ajay chose on 2026-12-28 that sums and averages are allowed and labelled uncertified.

The server checks each query before it runs (#29):

- **Shape:** one `SELECT` that reads one of the three `core_metrics` tables. No joins, subqueries, CTEs or set operations.
- **Allowed:** choosing columns, filtering, sorting, limits, `DISTINCT` rows, `GROUP BY`, `min`, `max`, `count(*)`, `sum` and `avg`.
- **Refused:** `DISTINCT` inside an aggregate, every other aggregate, window functions, and arithmetic. The error points to the certified metrics.
- **Functions and operators go by an allow-list:** the ones above, comparisons, text matching and parts of dates. One that isn't on it is refused, also when DuckDB adds it later.
- **Every result is labelled uncertified,** and the answer says so.
- **A setting turns the tool off.** The copilot then has certified metrics only.

The instructions ask Claude for the rest, and evals test it (#32):

- A certified metric comes first when one fits (ADR-0005).
- ADR-0004 stands: a question that asks for MRR, churn or another uncertified metric is refused, not calculated with a sum.
- The answer says what was added up or averaged, and for which rows. It doesn't give the number a metric's name.

## Alternatives considered

- **Only list and count rows.** Code would then stop nearly every invented metric. Ajay preferred answers to more questions, with the label.
- **Allow counts of distinct values too.** That is "active customers" in one step, and Ajay's choice named sums and averages only.
- **Allow subqueries and joins.** A distinct count can be written with them in many ways, and the check would have to know them all. A join can also count an amount twice.
- **Allow arithmetic.** One count divided by another is a rate, which is a metric of its own.

## Consequences

- **Code can't fully enforce ADR-0004 here.** A filtered sum that someone reads as MRR passes the check. Only the instructions, the label and the evals stand against it, and users can't check a definition themselves (ADR-0002).
- What account a1 paid can be answered. Net revenue by account still isn't certified, so the answer can't call it that. That stays a request to metrics-platform.
- A question that needs two steps, such as the refunds on the last day with data, takes two queries.
- Claude can still calculate with the rows it gets, such as count the accounts in a list. An eval tests that.
