# ADR-0004: Never invent a metric outside the certified list

- **Status:** Accepted; for SQL only partly enforced in code since [ADR-0033](0033-sql-tool-rules.md)
- **Date:** 2026-12-21

## Context

metrics-platform has 15 certified metrics. Users will ask for things it doesn't define, such as MRR, churn or active accounts. An LLM with SQL access can happily write its own definition, and a non-technical user (ADR-0002) will trust it.

## Decision

The copilot never computes a metric that isn't in metrics-platform's certified list. Such a question is refused or redirected to the closest certified metric, with an explanation. A SQL fallback exists only for **non-metric** questions (ADR-0005).

## Alternatives considered

- **Metrics only, no SQL at all.** Simplest and safest, but can't answer reasonable detail questions (for example, "which refunds happened on 3 Dec?") because `revenue_events` has no semantic model.
- **Unrestricted SQL.** Answers anything, but invents definitions silently: exactly the failure this project exists to prevent.

## Consequences

- Enforced server-side, not only in prompts, and tested as a hard safety gate in evals (ADR-0010).
- Missing metrics become issues for metrics-platform, where they get certified properly.
- The line between "a metric" and "a detail question" needs examples in the evals.
