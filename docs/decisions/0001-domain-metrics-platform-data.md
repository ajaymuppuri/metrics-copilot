# ADR-0001: Build on metrics-platform's SaaS billing and experiment data

- **Status:** Accepted
- **Date:** 2026-12-21

## Context

Text-to-SQL needs a dataset with real ambiguity and traps to be worth evaluating. The first suggestion was a messy e-commerce sample dataset on DuckDB and dbt. Ajay already has [metrics-platform](https://github.com/ajaymuppuri/metrics-platform), which turned out to hold B2B SaaS billing (multi-currency) and A/B experiment data, not e-commerce, with certified MetricFlow metrics and an MCP server.

## Decision

Build on metrics-platform's data, metrics and MCP server. This repo reads from it and does not edit it. Where metrics-platform's stack differs from the earlier default (DuckDB + dbt), metrics-platform's stack wins.

## Alternatives considered

- **New e-commerce sample dataset with deliberate mess.** Familiar domain and full control over traps, but means building and certifying a second semantic layer before any context work starts.

## Consequences

- The traps are already there: chargeback dating, refund + chargeback double subtraction, late refunds, open experiment windows, multi-currency (see the [summary](../background/metrics-platform-summary.md)).
- Anything that needs a new metric, dimension or column description is an issue for metrics-platform, not a patch here.
- This repo depends on metrics-platform's tool contracts; a change there can break the harness.
