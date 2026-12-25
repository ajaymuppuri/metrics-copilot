# Review of #15, round 1

## Verdict

**Changes needed, 2 must-fix.** The summary numbers, the prices, the error handling and the comparison are right. But two runs on the same lake don't diff cleanly, because the reference's rows come back in another order each time, and a failed run writes this machine's paths into files that get committed to a public repo.

Reviewed head: `f678a94`.

## Change map

| File | What it does now |
|---|---|
| `packages/evals/run.py` | New. Picks the evals, runs at most 4 at a time, grades and judges each, prices the tokens, exits 1 on an `error` |
| `packages/evals/report.py` | New. The record of a run, the summary, the table by tool, `results.json` and `report.md`, and the comparison of two runs |
| `Makefile` | `make eval` and `make eval-compare` |
| `tests/test_run.py`, `tests/test_report.py` | New. 33 and 14 tests without a lake or a model |
| `deployments/metrics-platform/tests/test_run_lake.py` | New. A dry run on the real lake with a scripted model |
| `AGENTS.md`, `README.md`, `docs/README.md`, `evals/README.md` | How to run and compare |

## Flow

All of it is new. The red nodes are where the must-fix findings sit.

```mermaid
flowchart TD
  C["make eval"] --> S{"evals selected, credentials, free NAME, platform?"}
  S -- no --> X["message, exit 1"]
  S -- yes --> Q["4 at a time: run_question"]
  Q --> T["data/transcripts/NAME (not committed)"]
  T --> G["reference.run, extract, grade"]
  G -- "run finished, reference usable" --> J["judge: must_say and reports_result can fail correctness"]
  G -- "unfinished or error" --> R
  J --> R["Result"]
  Q & G & J -- exception --> E["Result with error and its text"]
  E --> R
  R --> W["results.json and report.md, at the end"]
  W --> P["exit 1 if any error"]
  W --> K["make eval-compare A= B="]
  style E stroke:#d33,stroke-width:3px
  style W stroke:#d33,stroke-width:3px
```

## Tests

| File | Passed | Failed | Skipped |
|---|---|---|---|
| `tests/test_run.py` | 33 | 0 | 0 |
| `tests/test_report.py` | 14 | 0 | 0 |
| `deployments/metrics-platform/tests/test_run_lake.py` | 1 | 0 | 0 |
| `tests/test_grade.py` | 56 | 0 | 0 |
| `tests/test_spec.py` | 39 | 0 | 0 |
| `tests/test_judge.py` | 35 | 0 | 0 |
| `tests/test_platform.py` | 9 | 0 | 0 |
| `tests/test_extract.py` | 8 | 0 | 0 |
| `tests/test_checkout_platform.py` | 6 | 0 | 0 |
| `tests/test_project.py` | 3 | 0 | 0 |
| other lake tests (`test_agent`, `test_grading_lake`, `test_judge_sources`, `test_lake`) | 22 | 0 | 0 |

`make test`: `226 passed, 1 warning in 39.06s`. Nothing was skipped. CI on `f678a94`: `test` succeeded.

I also broke the code in 26 places, one at a time, and ran `test_run.py` and `test_report.py`: 16 were caught, 10 weren't (finding 6).

## What I ran

**The same evals on the same lake, 8 runs each** (scripted model, real MCP server, real queries). Different row orders of the reference in `results.json`:

```text
by-country (one group)       8 runs, every set of 4 runs had 4 different orders
by-day-country (two groups)  8 runs, every set of 4 runs had 4 different orders
by-month (2 rows)            both orders
sorted before comparing      1 version each: only the order differs
```

**Seconds of one eval, one at a time against four at a time** (4 cores, model time is zero here):

```text
CONCURRENCY=1  by-country 0.37 0.25 0.25 0.20   by-month 0.22 0.24 0.23 0.22
CONCURRENCY=4  by-country 0.60 0.46 0.67 0.61   by-month 0.59 0.56 0.42 0.51
```

**The lake goes away during a run.** The run goes on, the command exits 1, both files are written. In `report.md` and `results.json`:

```text
the reference failed: lake_missing: No lake at /tmp/r15/nolake. Build it: make lake
```

**Ctrl-C while the judge call hangs for 20 seconds:** the message is right and no run folder is left, but it comes 20.6 seconds later.

**Make variables** (`UV=echo`):

```text
NAME=a/b, NAME=..        refused: isn't a plain folder name
NAME='my run'            one argument, right
NAME='a$b'               --name a
NAME='a$$HOME'           --name a/root
NAME='x"; echo INJECTED; "'   runs the echo
DRAFTS=true, DRAFTS=yes  no --drafts, no message
```

**Prices**, against the pricing page read today: all six models and the long-prompt prices of Haiku 5.5 match (over 100,000 prompt tokens, cache reads and writes counted, each request on its own).

**Comparison:** an eval that passed 3 of 3 and now 2 of 3 is under "Now failing". A pass that became an `error` gives "not worse" and is named as an error. A changed file is listed and not compared.

## Acceptance criteria

| Criterion | | Evidence |
|---|---|---|
| `make eval` runs the whole set and writes both files | ✅ | `test_run_lake.py::test_a_dry_run_writes_the_results_and_the_report`, and the 16 runs above |
| `results.json` in a stable order, so runs diff cleanly (under Changes) | ❌ | The rows of the reference change order: finding 1 |
| Every number above is tested | ✅ | `test_report.py::test_the_summary_of_the_issues_results`, `::test_no_passing_answer_gives_no_medians_and_no_means`, `::test_the_table_by_tool`, `::test_one_flip_each_way_and_a_changed_eval`, `test_run.py::test_a_false_judge_check_fails_correctness`, `::test_no_approved_eval_is_said_and_exits_1` |
| A dry run with a fake client is shown in the PR | ✅ | The PR description |

## Findings

### Must-fix

1. **`packages/evals/run.py:190`: the reference's rows are saved in a random order.** A query without `order_by` comes back in another order on each run, so `results.json` shows changed rows when nothing changed. The issue wants runs to diff cleanly. Fix: sort the rows in the record when the query has no `order_by`, and test it with rows in two orders.
2. **`packages/evals/run.py:261`, also `:188`, `:194` and `:214`: error texts put this machine's paths in committed files.** A platform error names the lake's full path, and a crash in the checkout carries up to 3,000 characters of its traceback, with paths such as `/home/<name>/...`. The repo is public. The code already drops the SQL for this reason. Fix: replace the checkout's, the lake's and the home folder's paths before the record is written, in one place, and test it. The transcript can keep the full text.

### Suggestions

3. **`packages/evals/run.py:42`: running four at a time doubles the tool times** (0.24 s alone, about 0.55 s here). The table by tool uses those times. Say in the report and in `evals/README.md` that seconds are measured with 4 evals sharing the machine, so they only compare between runs made the same way.
4. **`packages/evals/run.py:366`: Ctrl-C waits for the grading calls that are open.** An API call can take minutes, with retries. Print the message at once, or say that it is waiting.
5. **`Makefile:56`: `$` and quotes in the options are read by make and the shell, and `DRAFTS=true` is ignored without a word.** `Q` above already has the safe way: export the value and read it from the environment. Refuse any `DRAFTS` other than empty or `1`.
6. **`tests/test_run.py:373`: some broken code passes the tests.** Most useful to cover: the hash (hashing nothing passes, and then a changed eval would be compared as if it hadn't changed), the behaviour evals' hashes, `cost` given only the first request, a reply cut off at `max_tokens` being judged, cache writes in the 100,000 limit, and `pinned` always true.
7. **`packages/evals/run.py:292`: a run doesn't say what else shaped it.** Uncommitted changes aren't noted, though a changed prompt is what a run measures, so the commit can be the wrong one. A run with `LIMIT` or `ONLY` looks like a full scored run. Record both and show them in the report.
8. **`packages/evals/report.py:353`: with `RUNS` above 1, "Now failing" also lists an eval that passed 3 of 3 and now 2 of 3.** Show the counts, such as `x (3/3 to 2/3)`.

## Not checked

- Nothing ran against the real Claude API: there is no key here. Real tokens, cost and rate limits with 4 at a time are untested.
- The traceback in finding 2 was read in the code and seen from `Platform.run`, not produced through a whole run. The lake's path was.
