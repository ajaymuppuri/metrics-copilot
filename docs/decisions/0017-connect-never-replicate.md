# ADR-0017: Connect to metrics-platform's lake, never replicate it; evals hold the query

- **Status:** Accepted
- **Date:** 2026-12-22

## Context

Evals need data to run on. Ajay: "my concern is that you are building a parallel lake that exists in metrics platform which I don't want to replicate here at any point". At work this repo would connect to the lake the platform already builds. He also wants the query to be right above all, because a right query can then run on the real lake.

## Decision

### Connect, never replicate

This repo reads the lake metrics-platform builds, in metrics-platform's own checkout. It has no lake build steps, no copy of the data and no second set of models. The deployment's `source.yaml` only says where things are: the repo, branch and pinned commit, the checkout (`METRICS_PLATFORM_DIR` overrides it), the folder of the lake and the tables Claude may read. Code is run with the checkout's own Python and `MetricsService`, read-only. A checkout at another commit is a warning.

CI and machines without metrics-platform run `make platform`: a clone at the pinned commit, then metrics-platform's own `make install` and `make lake`, and nothing else.

### Query first

- An eval holds the **reference query**: certified metrics, filters, dates and grain. No expected number.
- Grading runs the reference on the lake Claude just used and compares the rows with those of Claude's own queries. It passes only if the expected metric was used and the rows are the same.
- The written answer must then report that result correctly.
- Reference SQL is added in Phase 2, with the SQL tool.
- A reference that returns nothing can't show anything, so it's an error, not a pass.
- The baseline and later runs stay comparable while the data grows, because each run is graded against its own lake.

This replaces the expected numbers of [ADR-0009](0009-eval-authoring.md), the result match of [ADR-0010](0010-grading.md), and the eval lake's build and the stored-answer check of [ADR-0016](0016-deployment-folder-and-eval-sync.md). The rest of those stands.

## Alternatives considered

- **A fixed lake built here from metrics-platform's test fixtures.** Its numbers are known and worked out by hand, but it is a parallel lake to keep in step, which Ajay doesn't want.
- **Stored expected numbers.** They go stale whenever the data grows, and a right number can come from a wrong query.

## Consequences

- Tests and evals need a built lake, and fail without one. They assert no numbers from it.
- A wrong definition in metrics-platform gives the reference and Claude the same wrong rows. Checking the numbers is metrics-platform's job, with its own tests.
- A lake with no rows for a question (the generated one has no experiment visitors) makes that eval an error until there is data.
