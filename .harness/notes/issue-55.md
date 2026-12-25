# Issue #55: See what changed in metrics-platform (`make platform-diff` and the sync workflow)

## Ajay

## Round 0: implementer

- Columns are read from each lake, not from `manifest.json`: the manifest lists only documented columns (17 of `daily_revenue`'s 30), so the others could come or go unseen.
- A lake from an earlier day is built again, as the platform generates its history up to today and `make platform` would keep the old one.
- A later option of the lake build has to live in `scripts/checkout_platform.py` or the deployment folder. One added only to the `platform` recipe of the `Makefile` isn't picked up.
- The test on real commits was run by hand, not in `make test`, which would gain two lake builds. `e0fe005` to `047ce09`: no metric added or removed, a new owner on all 15, 4 teams and ADR-0010 added, and the same rows for a query of each of the 11 revenue metrics.
- A derived metric is listed as changed when a measure under it changes, not when only an input metric's definition does (that input is listed).
- [for Ajay] On 2026-12-25 metrics-platform's `main` was at `9eae85b`, one decision record past the pin, so the first run after the merge should open a pull request. It needs the Actions setting in the issue first.
- Proposed rule (repo): when a report or check lists a table's columns, read them from the lake, not from dbt's manifest.

## Round 1: reviewer

- The default run, both lakes built from nothing, took 2 min 46 s and gave a right report (`047ce09` to `70671bd`: two decision records).
- Not checked: the workflow on GitHub itself.
- [for Ajay] The sync pull request needs a green `harness/review` too, like any other, so it can't be merged on a green `test` alone.
- [for Ajay] Before the first run, turn on Settings > Actions > General > "Allow GitHub Actions to create and approve pull requests".
- Proposed rule (repo): a workflow step that runs metrics-platform's code gets no write token.

## Round 1: implementer

- All six suggestions taken. The six time limits are gone: the workflow has its own, and a limit on `make` left dbt writing to the lake.
- The value limit is raised to 5,000 characters rather than cutting around the difference: less code.
- The build step gets no token, but it still runs on the same runner as the step that pushes, so it could tamper with what that step runs. Closing that needs two jobs, not done here.

## Round 2: reviewer

- All six suggestions settled, no new findings.
- The build and the push share a runner. Accepted: metrics-platform is Ajay's own repo, the token covers this repo only, and `main` is protected.
- CI on `812231c` failed on a 503 while looking up uv's version, before any code of this repo ran.
- [for Ajay] Before the first run, turn on Settings > Actions > General > "Allow GitHub Actions to create and approve pull requests".
- [for Ajay] After the merge, start `platform-sync` once by hand: it is the last acceptance criterion.
