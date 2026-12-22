# ADR-0017: Evals run on metrics-platform's test fixtures, at a pinned commit

- **Status:** Accepted
- **Date:** 2026-12-22

## Context

Expected answers must come from metrics-platform's verified numbers ([ADR-0009](0009-eval-authoring.md)), so the evals need a lake that doesn't change between runs. metrics-platform has two test fixtures, revenue (2026-11-01..03) and experiments (2026-11-01..09), small enough that every number in them was worked out by hand.

## Decision

The eval lake is built from those two fixtures, taken from metrics-platform at the commit in the deployment's `source.yaml` ([ADR-0016](0016-deployment-folder-and-eval-sync.md)). `make eval-lake` builds it in `data/eval-lake` with metrics-platform's own loader and `make lake`, and editing nothing there.

## Alternatives considered

- **Data generated with seed 42.** Much richer (hundreds of accounts over the whole history), but nobody has worked out its numbers by hand, so expected answers would come from the system being graded.

## Consequences

- Questions can only be about what the fixtures hold: a few accounts, three days with money, one experiment.
- The lake changes only when the pinned commit does. A new commit rebuilds it, and `make test` checks the hand-worked values against it.
- The lake is rebuilt in place, because DuckLake's catalog stores absolute paths. A moved repository needs `make eval-lake FORCE=1`.
