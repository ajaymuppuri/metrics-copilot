# Issue #10: Fixed eval lake from metrics-platform's fixtures (Phase 0 2/10)

## Ajay

## Round 0: implementer

- The lake is rebuilt in place (the issue's second option), not built in a temporary folder and renamed: DuckLake stores absolute paths. `data/eval-lake/built-from` is written last, so a failed build never looks finished.
- The stamp holds the checkout's `HEAD`, so `METRICS_PLATFORM_DIR` at another commit is recorded as what it is. Uncommitted changes there don't rebuild; `FORCE=1` does.
- `make lake` is run with `DAGSTER_PORT=0 API_PORT=0`: it refuses while anything answers on metrics-platform's ports, which guards the checkout's own lake, not the eval lake.
- `make platform` reinstalls only when the commit changes or `.venv` is gone or broken (stamp in `.venv/installed-commit`).
- CI caches `~/.duckdb/extensions` with the two `data/` folders: the platform's install downloads them, and a cached checkout skips the install.
- `make lake` builds every day from 2026-11-01 to today, so the eval lake build gets slower as time passes (about 45s of dbt today, 52 days). The numbers don't change.
- [for Ajay] ADR-0017 is new; an issue built in parallel may have taken the same number.

## Round 1: reviewer

- The lake is the same whatever day it's built: builds ending 2026-11-10, 2026-12-22 and 2027-03-01 have identical rows in all 33 tables.
- `DAGSTER_PORT=0 API_PORT=0` is safe: with the checkout's API running, its own lake didn't change and all its answers stayed the same. Not tried with Dagster running.
- The lake's stamp covers the lake only, but queries also need the checkout's `dbt/target`. Whatever uses the lake next (#12, #55) needs both from the same commit.
- [for Ajay] Building only the fixtures' nine days gives the same lake in 22 s instead of 38 s and growing, but uses two metrics-platform commands instead of `make lake`. Asked as a design question on the PR.
- Proposed rule (repo): a "finished" stamp is deleted before anything it vouches for, and written after everything.

## Round 1: implementer

- Both must-fixes are in `build_lake.py`: the stamp is deleted before the old lake (and `rmtree` errors are no longer ignored), and the build is skipped only if the checkout also has `dbt/target/semantic_manifest.json`.
- The second check is that the file exists, not which commit it was parsed from: a checkout moved to another commit and back, without a build here, keeps that other commit's manifest. `FORCE=1` rebuilds.
- Kept `make lake` (the reviewer's design question): the issue prescribes it and nothing breaks, it only gets slower.

## Round 2: reviewer

- Both fixes hold: the lake was rebuilt after a delete interrupted at 5, 49 and 96 files, after cloning `data/platform` again, and with a second checkout through `METRICS_PLATFORM_DIR`.
- [for Ajay] Passed, waiting for your OK. `make lake` stays, so the eval lake build slows down as the date moves on (38 s of dbt now, about 85 s by March 2027).

## Round 3: implementer (rework)

- #10 was rewritten: the fixture-built eval lake is gone, and this repo connects to the lake metrics-platform builds. Rounds 0 to 2 are about the old approach.
- `make platform` deletes its own clone's `data/` before building: `make lake` treats a half-generated history (an interrupted run) as complete, so it would be kept. It never touches another checkout.
- It passes `CLICKHOUSE=0` to `make lake` as well as `make install`; it changes nothing that is built.
- "Latest day" in `make connect` is the latest day any certified metric has a row for, so no metric or table is named in `packages/`.
- Checked from nothing in a temporary clone: `make platform` 99 s (packages already in uv's cache), then 16 passed. CI itself runs on the push.
- [for Ajay] ADR-0015 still says "Finance 4,633.89 and Sales 5,202.99 on the eval lake". That lake is gone; #10 names only ADR-0009, 0010 and 0016 to update, so #51 and #52 need the wording fixed.

## Round 3: reviewer

- The rework holds: no build steps of our own, and `DELETE`, `CREATE` and `COPY TO` through `Platform.run` are refused.
- `make platform` treats any `data/platform` as its own clone: with a symlink there to a user's checkout, it deleted that checkout's lake and detached its branch (tried on a copy).
- After an interrupted `make platform`, `make connect` and `make test` pass on half the revenue.
- [for Ajay] Until the first must-fix is in, don't link or put your own metrics-platform checkout at `data/platform`: `make platform` would delete its lake.
- Proposed rule (repo): a script deletes only what it can prove it made (a marker it wrote), never what merely sits at the expected path.

## Round 4: implementer

- One file replaces the `built-from` stamp: `.git/made-by-make-platform` marks the clone as the script's own, holds the commit whose lake is complete, and is empty while a build is unfinished. `find` refuses an empty one.
- A `data/platform` cloned by the earlier script has no marker, so `make platform` stops on it: move it away or delete it once. CI's cache key already hashes the script, so no old entry is restored.
- An interrupted run was checked with a stand-in and by emptying the marker of a real build, not by stopping a real `make lake`.

## Round 4: reviewer

- Both fixes hold in real runs: a checkout without the marker or behind a symlink is unchanged file by file, and a real `make lake` stopped halfway is refused until `make platform` runs again.
- A clone killed with SIGTERM or SIGKILL leaves a `data/tmp...` folder. It blocks nothing, but nothing removes it either.
- [for Ajay] Passed, waiting for your OK. A `data/platform` made by an earlier version of this branch has no marker: `make platform` stops on it, so delete it once.
