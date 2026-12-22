# Review of #10, round 2

## Verdict

**Passed, 0 must-fix. Not an approval yet: that waits for Ajay's OK.** Both must-fixes from round 1 are fixed. I ran the same failure cases again and each one now rebuilds the lake. Each fix has a test that fails without it.

Reviewed head: `ee99244`. This round covers the changes since round 1; the expected values, the calendar check and the port 0 check are in [round 1](round-1.md).

## Change map

Changed since round 1:

| File | What it does now |
|---|---|
| `deployments/metrics-platform/build_lake.py` | Deletes the stamp before the old lake, no longer hides `rmtree` errors, and skips the build only if the checkout has `dbt/target/semantic_manifest.json` |
| `deployments/metrics-platform/tests/test_build_lake.py` | Tests both: a missing manifest rebuilds, an interrupted delete leaves no stamp |

Unchanged since round 1:

| File | What it does |
|---|---|
| `deployments/metrics-platform/source.yaml` | Pins the repo, branch, commit and the three readable tables |
| `scripts/checkout_platform.py` | Clones and installs the pinned commit |
| `Makefile`, `.github/workflows/ci.yml` | `make platform`, `make eval-lake`; CI caches the checkout and the lake |
| `deployments/metrics-platform/tests/test_eval_lake.py` | Checks the hand-worked values through `MetricsService` |
| `tests/test_checkout_platform.py`, `tests/test_project.py`, `pyproject.toml` | Install once per commit; `packages/` never names `deployments/`; where pytest looks |
| `docs/decisions/0017-evals-run-on-fixtures.md`, index, `AGENTS.md`, `README.md`, `docs/` | The ADR, commands, layout and status |

## Flow

```mermaid
flowchart TD
    T["make test"] --> E["make eval-lake"]
    E --> S{"stamp = checkout's commit?"}
    S -- yes --> M{"semantic manifest in<br/>the checkout? (new)"}
    M -- "yes, no FORCE" --> N["already built"]
    S -- no --> U["delete the stamp first (new)"]
    M -- no --> U
    U --> D["delete the old lake,<br/>errors stop the build (new)"]
    D -- "interrupted or fails" --> Z["no stamp: rebuilt next time"]
    D --> L["copy fixtures, make lake"]
    L -- fails --> Z
    L --> W["write the stamp last"]
    N --> Q["pytest"]
    W --> Q
```

## Tests

| File | Passed | Failed | Skipped |
|---|---|---|---|
| `deployments/metrics-platform/tests/test_build_lake.py` | 3 | 0 | 0 |
| `deployments/metrics-platform/tests/test_eval_lake.py` | 5 | 0 | 0 |
| `tests/test_checkout_platform.py` | 1 | 0 | 0 |
| `tests/test_project.py` | 2 | 0 | 0 |

Last line of `make test`: `11 passed in 2.50s`. CI on `ee99244`: `test` succeeded. It built the lake from nothing (`Built ... from 047ce09`), then `11 passed in 2.78s`, none skipped.

## What I ran

In a fresh clone at `ee99244`, outside the worktree.

### Fresh clone

```text
$ make eval-lake
Built /tmp/rev10b/fresh/data/eval-lake from 047ce09        (63 s in all)
$ make eval-lake
/tmp/rev10b/fresh/data/eval-lake is already built from 047ce09
$ git -C data/platform status --short                      (empty)
```

### Interrupted while deleting the old lake

Ctrl-C raised after n files were deleted, on a forced rebuild, as in round 1:

```text
interrupted after 5 files    left: catalog.sqlite lake landing     (no built-from)
$ make eval-lake             -> Built ... from 047ce09
interrupted after 49 files   left: catalog.sqlite lake landing
$ make eval-lake             -> Built ... from 047ce09
interrupted after 96 files   left: catalog.sqlite landing
$ make eval-lake             -> Built ... from 047ce09
```

### A second checkout at the same commit

```text
$ rm -rf data/platform && make test                        (cloned again, lake kept)
Built /tmp/rev10b/fresh/data/eval-lake from 047ce09
11 passed
$ make test METRICS_PLATFORM_DIR=/tmp/rev10b/other         (installed, no dbt/target)
Built /tmp/rev10b/fresh/data/eval-lake from 047ce09
11 passed
$ make test METRICS_PLATFORM_DIR=/tmp/rev10b/other
eval-lake is already built from 047ce09
11 passed
```

### The new tests catch the old bugs

In a copy, with one fix removed at a time:

```text
without "and manifest.exists()"  -> test_builds_only_when_something_it_needs_changed_or_forced fails
without "stamp.unlink(...)"      -> test_an_interrupted_delete_never_looks_finished fails
both back                        -> 3 passed
```

## Acceptance criteria

| Criterion | | Evidence |
|---|---|---|
| `make eval-lake` builds the lake from a fresh clone and every value matches | ✅ | "Fresh clone", `test_eval_lake.py` (5 tests); values worked out by hand in round 1 |
| Nothing in the checkout's tracked files changes | ✅ | "Fresh clone": `git status` is empty |
| CI builds the lake and runs the tests, with none skipped | ✅ | CI log on `ee99244`: `Built ... from 047ce09`, `11 passed` |
| A failed build never looks finished (from "Changes") | ✅ | "Interrupted while deleting the old lake", `test_a_failed_build_never_looks_finished`, `test_an_interrupted_delete_never_looks_finished` |
| `METRICS_PLATFORM_DIR` uses an existing checkout (from "Changes") | ✅ | "A second checkout at the same commit" |
| A second `make eval-lake` does nothing; a changed commit rebuilds | ✅ | "Fresh clone", `test_builds_only_when_something_it_needs_changed_or_forced` |
| No file in `packages/` contains `deployments/` | ✅ | `tests/test_project.py::test_no_file_in_packages_names_the_deployments_folder` |

## Findings

None new. Round 1's three:

1. **[must-fix]** Interrupted delete: fixed.
2. **[must-fix]** Missing semantic manifest: fixed. What is left is narrow: the check is that the file exists, not which commit it came from. That matters only for your own checkout, moved to another commit, parsed there and moved back. `FORCE=1` rebuilds it, and the implementer's note says so.
3. **[design-question]** `make lake` or a fixed date range: `make lake` stays, as the issue asks. The build gets slower with the date, and the numbers don't change.

## Not checked

- The build with Dagster running (round 1 tried only the API).
- A real change of date (round 1 used dbt's date range instead).
- A delete that fails on permissions: I interrupted it, but didn't make it fail that way.
