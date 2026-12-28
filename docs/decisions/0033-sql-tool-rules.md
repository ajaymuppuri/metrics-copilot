# ADR-0033: The SQL tool lists and counts rows, and calculates nothing else

- **Status:** Proposed, until Ajay accepts it (#28)
- **Date:** 2026-12-28

## Context

ADR-0004 bans invented metrics and ADR-0005 limits SQL to three tables. The tables alone don't stop an invented metric: `sum(amount_eur)` with a filter is MRR, and `count(DISTINCT account_id)` is "active customers". Refusing those functions isn't enough either. On a local lake, these all gave the same 500 accounts as `count(DISTINCT account_id)`:

- `count(*)` over a subquery with `SELECT DISTINCT`, with `GROUP BY`, or with `UNION`
- `count(*)` of the rows for which `NOT EXISTS` finds no earlier row of the same account

And one `count(*)` divided by another is a conversion rate.

## Decision

The server checks each query before it runs (#29), and refuses what isn't allowed here.

- **Shape:** one `SELECT` that reads one of the three `core_metrics` tables. No joins, subqueries, CTEs or set operations.
- **Allowed:** choosing columns, filtering, sorting, limits, `DISTINCT`, `GROUP BY`, `min`, `max` and `count(*)`. So `count(*)` always counts rows of a table: "which refunds happened on 2 November?" and "how many were there?".
- **Refused:** `sum`, `avg`, `count(DISTINCT ...)`, every other aggregate, window functions, and arithmetic. The error points to the certified metrics.
- **Functions and operators go by an allow-list:** comparisons, text matching and parts of dates. One that isn't on it is refused, also when DuckDB adds it later.
- **A setting turns the tool off.** The copilot then has certified metrics only.

## Alternatives considered

- **Allow the three tables and trust the prompt for the rest.** More flexible, but AGENTS.md wants the rule in code.
- **Allow sums and averages, labelled uncertified.** "Net revenue for account a1" would work. But users can't tell a wrong definition from a right one (ADR-0002), label or not.
- **Allow subqueries and joins, and look for distinct counts inside them.** There are many ways to write one, and the check has to know them all.
- **No counting at all.** Blocks harmless questions.

## Consequences

- "Net revenue for account a1" is refused, because account isn't a dimension of the certified metric. That becomes a request to metrics-platform.
- A question that needs two steps, such as the refunds on the last day with data, takes two queries.
- Claude can still add up or count the rows it gets. Code can't stop that, so an eval tests it (#32).
- `count(*)` can repeat a certified count, such as chargebacks opened, on another date. The certified metric comes first (ADR-0005), and the evals check that.
