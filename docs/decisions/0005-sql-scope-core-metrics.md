# ADR-0005: The SQL fallback reads only `core_metrics`

- **Status:** Accepted
- **Date:** 2026-12-21

## Context

ADR-0004 allows SQL for non-metric questions. The podcast's guest found the semantic layer alone wasn't enough, and that agents needn't read only the gold layer. But each layer lower down means more columns, more joins and more ways to get numbers wrong. metrics-platform's own MCP server allows no free-form SQL at all.

## Decision

The SQL tool, in this repo's MCP server, reads only `core_metrics.revenue_events`, `core_metrics.daily_revenue` and `core_metrics.experiment_visitors`, read-only. This is enforced server-side (allow-listed tables), not only in the prompt. Its answers are labelled *uncertified*, and a certified metric is always preferred when one fits.

**Since 2026-12-31** it also reads `core_metrics.product_events` and `core_metrics.product_changes` ([ADR-0040](0040-linking-product-to-revenue.md)).

## Alternatives considered

- **`base` layer.** More detail (accounts, subscriptions, invoices), but joins, FX conversion and business rules would be redone ad hoc, with high risk of wrong numbers.

## Consequences

- Questions that need `base` detail (for example, subscription history) are out of scope for now.
- The guard needs its own tests (queries on other schemas are rejected) and evals (Phase 2).
- This is a deliberate step past metrics-platform's "no free-form SQL" rule, done here and not there.
