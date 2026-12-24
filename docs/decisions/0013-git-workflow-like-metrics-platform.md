# ADR-0013: Set up git and CI the way metrics-platform does

- **Status:** Accepted; `harness-review.yml` is no longer an unchanged copy ([ADR-0019](0019-reviews-as-reviewer-bot.md))
- **Date:** 2026-12-21

## Context

Ajay asked for this repo's git structure to match [metrics-platform](https://github.com/ajaymuppuri/metrics-platform), so the two repos work the same way and `/harness:run-epic` ([ADR-0012](0012-build-with-agents-harness.md)) can run here. metrics-platform has:

- a `Makefile` as the single entry point (`make lint`, `make test`, `make hooks`), and a pre-commit hook that runs `make lint`;
- a `CI` workflow with one job named `test` that runs the same `make` targets as a laptop;
- `harness-review.yml`, which turns the reviewer's verdict into the `harness/review` status;
- `readme-packages.yml`, which keeps the README's package table in step with `uv.lock`;
- a ruleset on `main`: no deletion, no force-push, pull requests required, and the `test` and `harness/review` checks required and up to date;
- the `epic` label on the epic issue;
- a Python `.gitignore` plus `data/` and `.claude/worktrees/`, and `.python-version` 3.12.

This repo has no code yet (Phase 0 adds it), so some of these have nothing to run.

## Decision

Copy the structure now, with `make test` checking only what exists:

- `Makefile` with `help`, `install`, `hooks`, `lint` and `test`. `lint` runs `scripts/check_links.py`, which fails on a relative Markdown link to a missing file (standard library only, so it needs no install). Phase 0 adds the Python environment, ruff and pytest behind the same targets.
- `.pre-commit-config.yaml` copied from metrics-platform; `make hooks` installs it with `uv tool run pre-commit`, since there is no `.venv` yet.
- `.github/workflows/ci.yml` with one `test` job running `make lint` and `make test`, so the check has the same name as in metrics-platform.
- `harness-review.yml` copied unchanged.
- `.gitignore` and `.python-version` as in metrics-platform, without the dbt and lake entries.

Left for later:

- `readme-packages.yml`: there are no dependencies or package table yet. It comes with Phase 0's `pyproject.toml`.
- The ruleset on `main` and the `epic` label are GitHub settings, not files. They are applied separately, once Ajay agrees, because a required `harness/review` check blocks every merge that the reviewer hasn't approved.

## Alternatives considered

- **Wait for Phase 0 and add CI with the code.** Less to maintain now, but the first agent-built PRs would land without a `test` check, and the harness's merge rule ("CI is green") could never hold.
- **Copy the whole metrics-platform Makefile.** Most of it runs the lake, dbt and Dagster, which this repo only reads; it would be dead code here.

## Consequences

- `make test` passing means only that the docs' links resolve until Phase 0 extends it.
- Phase 0 must keep the job named `test` and the hook running `make lint`, so the ruleset doesn't need to change.
