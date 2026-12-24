# Review of #10, round 1

## Verdict

**Changes needed: 2 must-fix.** Every number is right and the build is reproducible, but the "is it already built?" check is wrong in two cases: an interrupted rebuild leaves a half-deleted lake that counts as finished, and a second checkout at the same commit makes `make test` fail. Both are small fixes in `build_lake.py`.

Reviewed head: `60fd6c4`.

## Change map

| File | What it does now |
|---|---|
| `deployments/metrics-platform/source.yaml` | Pins the repo, branch, commit and the three readable tables |
| `scripts/checkout_platform.py` | Clones, checks out and installs the pinned commit; skips if already installed |
| `deployments/metrics-platform/build_lake.py` | Copies the two fixtures, runs metrics-platform's `make lake` into the lake folder, writes the commit last |
| `Makefile` | `make platform`, `make eval-lake`, `DEPLOYMENT`, `METRICS_PLATFORM_DIR`, `FORCE=1`; `make test` builds the lake first |
| `.github/workflows/ci.yml` | Caches the checkout, the lake and DuckDB's extensions |
| `deployments/metrics-platform/tests/test_eval_lake.py` | Checks the hand-worked values through the checkout's `MetricsService` |
| `deployments/metrics-platform/tests/test_build_lake.py` | When it builds, and that a failed `make lake` leaves no stamp |
| `tests/test_checkout_platform.py` | One install per pinned commit |
| `tests/test_project.py` | No file in `packages/` names `deployments/` |
| `pyproject.toml` | pytest looks only in `tests/` and `deployments/` |
| `docs/decisions/0017-evals-run-on-fixtures.md`, index | ADR: evals run on the pinned fixtures |
| `AGENTS.md`, `README.md`, `docs/README.md`, `docs/plan.md`, `docs/background/metrics-platform-summary.md` | Commands, layout, status |

## Flow

```mermaid
flowchart TD
    T["make test"] --> E["make eval-lake (new)"]
    E --> P{"METRICS_PLATFORM_DIR set?"}
    P -- no --> C["checkout_platform.py (new):<br/>clone, checkout, install"]
    P -- yes --> U["use that checkout"]
    C --> S{"stamp = checkout's commit?"}
    U --> S
    S -- "yes, no FORCE" --> N["already built"]
    N --> X["must-fix 2: checkout may have<br/>no dbt/target, tests error"]
    S -- no --> D["rmtree the old lake"]
    D -- interrupted --> Y["must-fix 1: stamp survives,<br/>half a lake looks finished"]
    D --> F["copy experiments, landing.py fixture"]
    F --> L["make lake, ports 0"]
    L -- fails --> Z["no stamp: rebuilt next time"]
    L --> W["write stamp"]
    W --> Q["pytest"]
    N --> Q
```

## Tests

| File | Passed | Failed | Skipped |
|---|---|---|---|
| `deployments/metrics-platform/tests/test_build_lake.py` | 2 | 0 | 0 |
| `deployments/metrics-platform/tests/test_eval_lake.py` | 5 | 0 | 0 |
| `tests/test_checkout_platform.py` | 1 | 0 | 0 |
| `tests/test_project.py` | 2 | 0 | 0 |

Last line of `make test`: `10 passed in 2.60s`. CI on `60fd6c4`: `test` succeeded, `10 passed in 1.88s`, none skipped.

## Expected values, worked out from the fixture READMEs

- **2026-11-01:** 39.20 (a1) + 49.00 (a2) + 53.10 (a3, 59 x 0.90) + 53.10 (a4) + 8.79 (a5, 799 x 0.011) + 4,491.00 (a6) - 53.10 (a3's lost chargeback) = **4,641.09**. a1's chargeback was won, so it moves no money.
- **2026-11-02:** 20.00 + 23.00 (25 x 0.92) - 49.00 = **-6.00**. **2026-11-03:** -100 x 0.012 = **-1.20**. **Total: 4,633.89.**
- **org_a in DE:** a1 39.20 + 20.00, a6 4,491.00 = **4,550.20** (a2 is in France).
- **chargeback_rate:** 2 opened (a1, a3) / 6 card payments (a1, a3, a4, a5 invoices; two purchases) = **2/6**.
- **Experiment:** control is v1, v2, v6, v7, v10 = 5, of which v1, v6, v7 converted (v10's trial is exactly 168 h later, outside the window) = **3**. try_it_free is v3, v4, v8, v9 = 4, converted v3, v8, v9 = **3**. v5 saw both: **1 excluded**. 10 rows.
- **revenue_events:** 6 invoice lines + 2 discounts + 2 purchases + 1 refund + 1 credit + 6 card payments + 2 opened + 2 fees + 1 lost + 1 won = **24**.
- **daily_revenue:** I compared the count (10) with the issue and the table, and didn't work it out by hand.

All match the tests' hard-coded values and the lake.

## What I ran

### Fresh clone

```text
$ git clone ... fresh && git checkout 60fd6c4 && uv sync --frozen && make eval-lake
Copied the revenue fixture (17 files) ..., plus 0 header-only app files
raw.exposures all: 13 rows from 10 file(s)
Finished running 12 incremental models, 7 table models, 184 data tests
Built /tmp/rev10/fresh/data/eval-lake from 047ce09        (58 s in all)
$ git -C data/platform status --short                      (empty)
$ make eval-lake
/tmp/rev10/fresh/data/eval-lake is already built from 047ce09
```

### Another pinned commit

```text
$ sed -i 's/^commit:.*/commit: e0fe005.../' deployments/metrics-platform/source.yaml && make test
Built /tmp/rev10/fresh/data/eval-lake from e0fe005
10 passed
```

### Same lake as the calendar moves on

I built the same landing files through metrics-platform's `make dbt` with two other date ranges, and compared every row of all 33 tables with the PR's lake:

```text
dbt build --full-refresh --event-time-start 2026-11-01 --event-time-end 2027-03-01   85 s   identical
dbt build --full-refresh --event-time-start 2026-11-01 --event-time-end 2026-11-10   22 s   identical
/home/user/wt/issue-10/data/eval-lake (the implementer's build)                             identical
```

### Building while the checkout's API runs (the port 0 question)

The checkout had its own lake and its API was on port 8000.

```text
$ make -C data/platform lake DATA=.../eval-lake CLICKHOUSE=0
Services are running. Stop them first
$ make eval-lake FORCE=1          (with the API still up)
Built /tmp/rev10/fresh/data/eval-lake from 047ce09
```

The API answered 55 of 55 `net_revenue` queries during the build, all the same. The checksum of the checkout's own `landing/`, `lake/` and `catalog.sqlite` didn't change. Only `dbt/target/` was rewritten, from the same commit.

This is sound. metrics-platform's rule against working around the check names `make lake-reset`, `make reset` and `make run`, which delete the checkout's own lake. `make lake` with another `DATA` writes neither that lake nor its catalog, and the ports are used for nothing but the check. I tested this with the API, not with Dagster running.

### Interrupted while deleting the old lake (must-fix 1)

Ctrl-C raised after n of the 99 files were deleted, on a `--force` rebuild:

```text
interrupted after 5 files    left: built-from catalog.sqlite lake landing
$ make eval-lake             -> eval-lake is already built from 047ce09
interrupted after 49 files   left: built-from catalog.sqlite lake landing
$ make eval-lake             -> eval-lake is already built from 047ce09
interrupted after 96 files   left: built-from catalog.sqlite landing     (no lake/ at all)
$ make eval-lake             -> eval-lake is already built from 047ce09
```

### A second checkout at the same commit (must-fix 2)

`data/platform` removed and cloned again, with the lake left in place:

```text
$ make test
eval-lake is already built from 047ce09
NotReady: .../data/platform/dbt/target/semantic_manifest.json doesn't exist. Run `make dbt ARGS=parse` ...
5 passed, 5 errors
$ make eval-lake FORCE=1 && make test
10 passed
```

## Acceptance criteria

| Criterion | | Evidence |
|---|---|---|
| `make eval-lake` builds the lake from a fresh clone and every value matches | ✅ | "Fresh clone", "Expected values", `test_eval_lake.py` (5 tests) |
| Nothing in the checkout's tracked files changes | ✅ | "Fresh clone": `git status` is empty after each build |
| CI builds the lake and runs the tests, with none skipped | ✅ | CI log on `60fd6c4`: `Built ... from 047ce09`, `10 passed` |
| A failed build never looks finished (from "Changes") | ❌ | Holds when `make lake` fails; not when the delete is interrupted |
| `METRICS_PLATFORM_DIR` uses an existing checkout (from "Changes") | ❌ | "A second checkout at the same commit" |
| A second `make eval-lake` does nothing; a changed commit rebuilds | ✅ | "Fresh clone", "Another pinned commit" |
| No file in `packages/` contains `deployments/` | ✅ | `tests/test_project.py::test_no_file_in_packages_names_the_deployments_folder` |

## Findings

1. **[must-fix]** `deployments/metrics-platform/build_lake.py:33`: the old stamp is deleted along with everything else, in no fixed order. If `rmtree` is interrupted, or fails (`ignore_errors=True` hides that), the stamp can outlive the data, and the next `make eval-lake` says "already built". Delete the stamp first (`stamp.unlink(missing_ok=True)`), and ignore only a missing folder rather than every error. Test: a build whose `rmtree` raises leaves no stamp.
2. **[must-fix]** `deployments/metrics-platform/build_lake.py:29`: querying needs the checkout's `dbt/target/semantic_manifest.json` as well as the lake, but only the lake's stamp is checked. With `METRICS_PLATFORM_DIR` at another checkout of the same commit, a re-cloned `data/platform`, or after metrics-platform's `make reset`, the build is skipped and `make test` errors. Also require that file before skipping, with a test.
3. **[design-question]** `deployments/metrics-platform/build_lake.py:57`: `make lake` builds up to today, so it takes longer every week. The alternative is `raw_loader.py load-all`, then `make dbt ARGS="build --full-refresh --event-time-start 2026-11-01 --event-time-end 2026-11-10"`. It gave an identical lake in 22 s, stays at 22 s, and needs no port 0 workaround. Its cost is that this repo repeats two of `make lake`'s steps and a date range, and the issue asks for `make lake`. Which do you prefer?

## Not checked

- The build with Dagster running (only the API).
- A real change of date: I used dbt's date range instead of moving the clock.
- CI's cache restore: this report's own commit triggers that run. The result is in the review, if it finished in time.
