# Round 3: issue #10, PR #58 (first review of the reworked approach)

Reviewed head: `2ee8191`, the whole diff against `origin/main`.

## Verdict

**CHANGES NEEDED, 2 must-fix.** The new approach does what #10 asks: nothing here builds, copies or models data beyond metrics-platform's own `make install` and `make lake`, and reads are read-only. But `make platform` can delete the lake of a checkout it didn't create, and after an interrupted `make platform`, `make connect` and `make test` accept the half-built lake.

## Change map

| File | What it does now |
|---|---|
| `deployments/metrics-platform/source.yaml` | Repo, branch, pinned commit, checkout path, lake folder, readable tables |
| `deployments/metrics-platform/tests/test_lake.py` | 15 metrics, `net_revenue` not null, a schema for each readable table |
| `packages/evals/platform.py` | Finds the checkout and lake, says what is missing, runs code with the checkout's Python and `MetricsService` |
| `scripts/checkout_platform.py` | Clones at the pin, deletes the clone's lake, runs `make install` and `make lake`, writes a stamp |
| `tests/test_platform.py`, `tests/test_checkout_platform.py`, `tests/test_project.py` | Made-up checkouts, a stand-in platform, no `deployments/` in `packages/` |
| `Makefile`, `pyproject.toml` | `make platform`, `make connect`; pytest looks only in `tests` and `deployments` |
| `.github/workflows/ci.yml` | `make platform` (cached on the pin), then `make test` against it |
| `docs/decisions/0017-connect-never-replicate.md` | New: connect, never replicate; evals hold the query |
| ADR-0009, 0010, 0016 and the index | Status lines: which part 0017 replaces |
| `AGENTS.md`, `README.md`, `docs/README.md`, `docs/plan.md`, `docs/background/metrics-platform-summary.md` | Moved to the new approach |

## Flow

Everything is new. Red marks the two must-fix items.

```mermaid
flowchart TD
  P[make platform] --> G{"data/platform has .git?"}
  G -- no --> C[git clone] --> S
  G -- "yes, whoever made it" --> S{"stamp is the pin, files there?"}
  S -- yes --> N[nothing to do]
  S -- no --> D["delete the stamp and the data folder"]:::bad
  D --> K[checkout pin] --> M["platform: make install, make lake"]
  M -- ok --> W[write stamp]
  M -- failed or interrupted --> H["no stamp, half-built lake"]
  T["make connect, make test"] --> F{"find: files exist?"}
  F -- no --> E["PlatformError: what to run"]
  F -- yes --> R["run in the checkout Python, read-only"]
  H --> F
  F -. half-built lake accepted .-> R
  linkStyle 13 stroke:#c00
  classDef bad fill:#fdd,stroke:#c00
```

## Tests

| File | Passed | Failed | Skipped |
|---|---|---|---|
| `tests/test_checkout_platform.py` | 3 | 0 | 0 |
| `tests/test_platform.py` | 8 | 0 | 0 |
| `tests/test_project.py` | 2 | 0 | 0 |
| `deployments/metrics-platform/tests/test_lake.py` | 3 | 0 | 0 |

`make test`: `16 passed in 2.33s`. CI on `2ee8191`: `16 passed in 1.31s`, none skipped, after building with `make platform`.

## What I ran

### Connect, and nothing changes

Every file in the checkout outside `.git` was listed with size and time before and after `make connect` and `make test`.

```text
$ METRICS_PLATFORM_DIR=data/platform make connect
commit      047ce097b349a04d8f596ec065a07c8abc4f7950
latest day  2026-12-22
$ METRICS_PLATFORM_DIR=data/platform make test
16 passed in 2.33s
listing: unchanged; git status: clean; catalogs in the worktree: only data/platform/data/catalog.sqlite
```

### Read-only

Through `Platform.run`:

```text
DELETE FROM lake.core_metrics.daily_revenue  -> Cannot execute statement of type "DELETE" on database "lake" which is attached in read-only mode!
CREATE TABLE lake.core_metrics.x(i int)      -> Cannot execute statement of type "CREATE" ... read-only mode!
COPY (select 1) TO '/tmp/rev_out.csv'        -> file system operations are disabled by configuration
metric mrr                                   -> NotFound: No metric named 'mrr'.
net_revenue by day                           -> 52 rows, 0.9 s
```

### From nothing, in a throwaway clone

```text
$ make platform          Built the lake of 047ce09 in data/platform/data      1m39s
$ make platform          data/platform already has the lake of 047ce09        0.1s
$ METRICS_PLATFORM_DIR=data/platform make test     16 passed; platform's git status clean
$ make connect           (no checkout) No metrics-platform checkout: .../.git doesn't exist. Run `make install` and ...
$ pytest                 (no checkout) 13 passed, 3 errors: the lake tests fail, they don't skip
```

### A checkout make platform didn't create

A copy of a metrics-platform checkout with a lake, on branch `my-work`, with an extra landing file `MY_FILE`. `make platform` was stopped after a few seconds.

```text
data/platform -> symlink to that checkout
  before: branch my-work, landing/MY_FILE there
  after:  branch [] (detached), landing/MY_FILE gone: the lake was deleted and was being generated again
data/platform = that checkout itself, its lake built with metrics-platform's own `make lake`
  after:  landing/ and catalog.sqlite gone
```

No question or message in either case.

### Interrupted make platform

SIGINT to the process group during dbt's build of `core_metrics.daily_revenue`:

```text
$ make connect     latest day  2026-11-22        (exit 0)
$ make test        16 passed
net_revenue in total: 122815.44     (complete lake: 234796.83)
days in daily_revenue: 22, in revenue_events: 52
$ make platform    Built the lake of 047ce09; net_revenue 234796.83 again
```

So `make platform` itself recovers, but the connection doesn't notice.

`git clone` killed with SIGKILL: `.git` stays without a commit. Each later `make platform` ends in a traceback, `git ... rev-parse HEAD ... returned non-zero exit status 128`, until `data/platform` is deleted by hand.

## Acceptance criteria

| Criterion | | Evidence |
|---|---|---|
| No code, data or model here that builds a lake; only metrics-platform's `make install` and `make lake` | ✅ | The diff; `test_checkout_platform.py::test_runs_install_and_lake_once_for_each_pinned_commit` |
| With an installed checkout that has a lake, `make test` passes and creates no second lake | ✅ | "Connect, and nothing changes" |
| CI builds with `make platform`, connects, runs every test, none skipped | ✅ | The CI log of `2ee8191`: built, then 16 passed |
| Nothing in the checkout's tracked files changes | ❌ | True for `make connect` and `make test`. `make platform` checks out another commit in a checkout it didn't create, and deletes its lake: "A checkout make platform didn't create" |

## Findings

### Must-fix

1. **`scripts/checkout_platform.py:48-55`: `make platform` deletes the lake of a checkout it didn't create.** Any `data/platform` with a `.git` and no stamp loses `data/` (landing files included) and is moved to a detached commit. That covers a symlink to the user's own checkout, and a clone the user made there and built with metrics-platform's own `make lake`. #10 says the checkout is "read, never changed". Fix: delete and check out only in a clone the script made. For example, write a marker inside `.git` right after cloning, and stop with a message, changing nothing, when `data/platform` is a symlink or has no marker. Test both.
2. **`packages/evals/platform.py:75-81`: a half-built lake from an interrupted `make platform` is accepted.** `make connect` and `make test` pass with half the revenue. #10 says a failed or interrupted run is never taken for a finished one. Fix: have the script leave an "unfinished" file in `data/` from before the delete until the build is done, and have `find` fail on it with "run `make platform` again". A user's own checkout never has that file. Test it.

### Suggestions

3. **`scripts/checkout_platform.py:29-30`:** a killed `git clone` blocks every later run with a traceback, and `git()` hides git's own message. Cloning into a temporary folder next to it and renaming solves that, and gives the marker of finding 1 a natural place.
4. **`packages/evals/platform.py:76-87`:** the messages name `metrics-platform`, while `AGENTS.md` says code in `packages/` never names a deployment. The name can come from `source["repo"]`. Not blocking, since #10 itself prescribes `METRICS_PLATFORM_DIR` here.
5. **`AGENTS.md:11`:** "golden questions and answers" is the old story; an eval now holds a question and a reference query.

`platform.py` is a sound and small base: #12 gets the Python, the environment and the lake's folder, and #13 and #54 get `run`, at about a second a call, so they should send several queries per call.

## Not checked

- `make platform` while metrics-platform's services run. From reading: the old lake is deleted before `make lake` refuses.
- CI with a restored cache on the reviewed head: its run was the first, with an empty cache.
- macOS.
