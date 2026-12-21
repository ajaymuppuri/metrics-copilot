# ADR-0011: Small phases that each end usable

- **Status:** Accepted
- **Date:** 2026-12-21

## Context

This is a learning project, worked on a few hours a week with no deadline, but built so it could later be used at work.

## Decision

Split the work into small phases (see [plan.md](../plan.md)), each ending in something usable and measured by evals. Phase 0 (harness and baseline) comes first so every later phase can show its gain.

## Alternatives considered

None discussed: this records the constraint the other decisions were sized to.

## Consequences

- Each phase is one GitHub issue under epic #1, and may be several PRs.
- Work stays at production quality (tests, docs, ADRs) even though it's a learning project.
