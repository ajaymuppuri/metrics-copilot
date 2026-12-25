# ADR-0018: One YAML file per eval, checked strictly

- **Status:** Accepted
- **Date:** 2026-12-24

## Context

Drafting, running and grading evals are built separately ([#11](https://github.com/ajaymuppuri/metrics-copilot/issues/11)), so they need one format. Ajay reviews evals one by one ([ADR-0009](0009-eval-authoring.md)), an eval holds a query and not a number ([ADR-0017](0017-connect-never-replicate.md)), and some rule tests hold for any data platform ([ADR-0016](0016-deployment-folder-and-eval-sync.md)).

## Decision

- **One YAML file per eval, named `<id>.yaml`:** golden evals in `deployments/<name>/evals/golden/`, behaviour evals in `evals/behaviour/`, both in the same format. The fields are in [`evals/README.md`](../../evals/README.md).
- **Checked strictly** by a pydantic model: an unknown field, a key written twice, a `reference` that doesn't fit the behaviour, a `limit` without an `order_by` or a draft with a review date is an error. `make lint` runs the check.
- **A `reference` is exactly one kind:** `metrics`, `experiment`, `differ`, `not_certified` or `rule`, named by its key. `metrics` and `experiment` may be a list of accepted queries, and one list may hold both.
- **The cited source isn't a field:** it is the reference's metrics or experiment.
- **The check reads no lake.** Whether a metric or dimension exists is checked on the platform ([#54](https://github.com/ajaymuppuri/metrics-copilot/issues/54)).

## Alternatives considered

- **All evals in one file.** Less to open, but approving one eval changes a file they all share, and runs couldn't tell which evals changed between them.
- **A separate field for the source to cite.** It repeats the reference, and the two could disagree.
- **Check metric names along with the format.** Catches a typo sooner, but `make lint`, and so every commit, would need a built lake.

## Consequences

- A new kind of question, such as Phase 2's reference SQL, needs a new kind of `reference` in the model and here.
- A wrong metric name passes `make evals-check` and fails in #54's check.
