# ADR-0009: Claude drafts evals; Ajay reviews each one

- **Status:** Accepted; expected answers from verified numbers replaced by [ADR-0017](0017-connect-never-replicate.md)
- **Date:** 2026-12-21

## Context

"Define what good looks like first" (podcast note 1). Golden questions and answers are the ground truth for every later decision, so they must be right, but writing 50 by hand is slow at a few hours a week (ADR-0011).

## Decision

Claude drafts every eval (question, expected answer or behaviour, category), seeded from metrics-platform's verified numbers and its known traps. Ajay reviews and approves each one before it counts.

## Alternatives considered

- **Ajay writes all evals.** Most trustworthy, but too slow for the time available.

## Consequences

- Evals have a review status; drafts don't count in reported scores.
- Expected answers come from metrics-platform's verified numbers, never from the system being graded.
