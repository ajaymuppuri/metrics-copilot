# Round 4: issue #10, PR #58 (second review of the reworked approach)

Reviewed head: `0135c3e`. This round covers the changes since [round 3](round-3.md).

## Verdict

**Passed, 0 must-fix. Not an approval yet: that waits for Ajay's OK.** Both must-fixes of round 3 are fixed. I ran the same cases again on copies: `make platform` leaves a checkout it didn't make exactly as it was, and an interrupted build is refused until it's built again. Each fix has a test that fails without it.

## Change map

Changed since round 3:

| File | What it does now |
|---|---|
| `scripts/checkout_platform.py` | Clones into a temporary folder, marks the clone, renames it into place; stops on a symlink or an unmarked checkout; the marker is empty during a build and holds the commit after it |
| `packages/evals/platform.py` | Refuses a checkout whose marker is empty; messages take the platform's name from `source.yaml` |
| `Makefile` | `make platform` runs with `packages/` on the path, for the marker's name |
| `tests/test_checkout_platform.py`, `tests/test_platform.py` | Test the unmarked checkout, the symlink, a failed clone and an unfinished build |
| `AGENTS.md` | Says what `make platform` may change, and what an eval holds |

The rest of the PR is as in [round 3's change map](round-3.md#change-map).

## Flow

Green is new in this round.

```mermaid
flowchart TD
  P["make platform"] --> E{"data/platform exists?"}
  E -- "no" --> C["clone to a temporary folder, mark it, rename it"]:::new --> G
  E -- "yes" --> G{"no symlink, and marked?"}:::new
  G -- "no" --> X["stop with a message, nothing changed"]:::new
  G -- "yes" --> S{"marker is the pin, files there?"}
  S -- "yes" --> N["nothing to do"]
  S -- "no" --> D["empty the marker, delete the clone's lake"]:::new
  D --> M["checkout pin, platform's make install and make lake"]
  M -- "ok" --> W["write the commit in the marker"]:::new
  M -- "failed or interrupted" --> H["marker stays empty"]:::new
  T["make connect, make test"] --> F{"marker empty?"}:::new
  H --> F
  F -- "yes" --> U["PlatformError: run make platform again"]:::new
  F -- "no" --> R["run in the checkout's Python, read-only"]
  classDef new fill:#dfd,stroke:#080
```

## Tests

| File | Passed | Failed | Skipped |
|---|---|---|---|
| `tests/test_checkout_platform.py` | 6 | 0 | 0 |
| `tests/test_platform.py` | 9 | 0 | 0 |
| `tests/test_project.py` | 2 | 0 | 0 |
| `deployments/metrics-platform/tests/test_lake.py` | 3 | 0 | 0 |

`make test`: `20 passed in 2.47s`. CI on `0135c3e`: no cache found, `Built the lake of 047ce09`, then `20 passed in 1.56s`, none skipped.

I took each fix out in a copy and ran `tests/`:

| Taken out | Test that fails |
|---|---|
| The symlink check | `test_a_checkout_it_did_not_make_is_left_as_it_is[symlink]` |
| The marker check | `test_a_checkout_it_did_not_make_is_left_as_it_is[no marker]` |
| Emptying the marker before the delete | `test_an_interrupted_delete_is_not_taken_for_a_finished_build` |
| The check in `find` | `test_an_unfinished_build_is_refused` |

## What I ran

All in throwaway clones of `0135c3e`, except the first.

### Connect, and nothing changes

```text
$ METRICS_PLATFORM_DIR=data/platform make connect     latest day  2026-12-22
$ METRICS_PLATFORM_DIR=data/platform make test        20 passed in 2.47s
every file outside .git, by size and time: unchanged; git status: clean
$ make platform      data/platform already has the lake of 047ce09
```

### A checkout make platform didn't make

A copy of a checkout with a lake, on branch `my-work`, with an extra `landing/MY_FILE`. Before and after each run I compared the name, size and time of every file, `.git` included, and the branch.

```text
data/platform is                       make platform                       checkout
that checkout, no marker               exit 2, "isn't a clone that ..."    unchanged, on my-work
a symlink to it, no marker             exit 2, same message                unchanged, on my-work
a symlink to it, with a marker         exit 2, same message                unchanged, on my-work
a symlink to nothing                   exit 2, same message
a linked git worktree (.git is a file) exit 2, same message
```

### Interrupted make platform

SIGINT to `make platform` and everything it started, during dbt's build of `core_metrics.daily_revenue`:

```text
marker []; catalog.sqlite, manifest.json and semantic_manifest.json all there
$ make connect     Unfinished build: `make platform` didn't finish building ... Run `make platform` again.   (exit 2)
$ make test        17 passed, 3 errors (the lake tests), exit 2
$ make platform    Built the lake of 047ce09
$ make connect     latest day  2026-12-22
$ make test        20 passed; net_revenue 234796.83, as in round 3; platform's git status clean
```

SIGKILL during a rebuild over a finished lake: `make connect` refuses it in the same way. So it does while `make platform` is still running.

### Killed clone

```text
SIGINT     data/ is empty
SIGTERM    data/tmp... stays, no data/platform
SIGKILL    data/tmp... stays, no data/platform
$ make platform (after the SIGKILL)    Built the lake of 047ce09
```

## Acceptance criteria

| Criterion | | Evidence |
|---|---|---|
| No code, data or model here that builds a lake; only metrics-platform's `make install` and `make lake` | ✅ | Round 3's check of the whole diff, and this round's diff adds no build step; `test_checkout_platform.py::test_runs_install_and_lake_once_for_each_pinned_commit` |
| With an installed checkout that has a lake, `make test` passes and creates no second lake | ✅ | "Connect, and nothing changes" |
| CI builds with `make platform`, connects, runs every test, none skipped | ✅ | The CI log of `0135c3e`: built, then 20 passed |
| Nothing in the checkout's tracked files changes | ✅ | "Connect, and nothing changes" and "A checkout make platform didn't make"; `make platform` changes only its own clone, whose git status stays clean |

## Findings

No must-fix and no design question.

### Suggestions

1. **`.github/workflows/ci.yml:31`:** the cache key covers `scripts/checkout_platform.py`, but the marker's name now lives in `packages/evals/platform.py`. If that name ever changes, CI restores a clone with the old marker, and `make platform` stops on it in every run until the key changes. Adding `packages/evals/platform.py` to `hashFiles` prevents it. The name isn't likely to change.

The five findings of round 3 are fixed.

## Not checked

- CI with a restored cache: this head's run was the first with its key. `make platform` on a complete marked clone does nothing here.
- `make platform` while metrics-platform's services run. From reading: the clone's own lake is deleted before `make lake` refuses, and `make connect` then says to run `make platform` again.
- macOS.
