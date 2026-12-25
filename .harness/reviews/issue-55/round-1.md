# Review of #55, round 1

## Verdict

**Passed, 0 must-fix. Not an approval yet: that waits for Ajay's OK.** `make platform-diff` gave the right report on three real runs, and the workflow's shell steps did the right thing in six cases, including a branch with work no pull request holds, which it left alone. Six suggestions, none blocking.

Reviewed head: `55dcff4`.

## Change map

| File | What it does now |
|---|---|
| `packages/evals/platform_diff.py` | New. Builds both commits, compares results, metrics, columns, teams and decision records, and writes `data/platform-diff.md` |
| `.github/workflows/platform-sync.yml` | New. Mondays or by hand: runs it and opens the pull request that moves the pin |
| `scripts/checkout_platform.py` | Takes a commit, and then builds a lake from an earlier day again. Time limits |
| `packages/evals/platform.py` | `find` can be given a checkout. Time limits |
| `packages/evals/grade.py` | `words` is public, `same_result` is new. Grading itself is unchanged |
| `packages/evals/reference_check.py` | `resting_on` split out of `_queries`; the check runs the same queries as before |
| `Makefile` | `make platform-diff [TO=<commit>]` |
| `tests/test_platform_diff.py`, `tests/test_checkout_platform.py`, `deployments/metrics-platform/tests/test_platform_diff_lake.py` | 14 new tests |
| `AGENTS.md`, `docs/background/metrics-platform-summary.md` | The command, how to handle a sync pull request, how the pin moves |

## Flow

All new, except the build script and `reference.run`.

```mermaid
flowchart TD
  A["Monday 06:00 or Run workflow"] --> B{"sync pull request open?"}
  B -- yes --> S["stop, say so"]
  B -- no --> C["make platform-diff"]
  C --> D{"newest commit = pin?"}
  D -- yes --> U["Up to date, nothing built"]
  D -- no --> E["build both commits' lakes"]
  E -- fails --> X["run fails, no report, no pull request"]
  E --> F["compare results, definitions, columns, ADRs"]
  F --> G["data/platform-diff.md"]
  G --> H{"branch left over?"}
  H -- "last commit is in a closed PR" --> I["delete it"]
  H -- "has other commits" --> X2["fail, branch kept"]
  H -- no --> J["commit the pin, push, open the PR"]
  I --> J
  J -- "setting is off" --> X3["delete the new branch, fail, name the setting"]
```

## Tests

| File | Passed | Failed | Skipped |
|---|---|---|---|
| `tests/test_platform_diff.py` | 12 | 0 | 0 |
| `tests/test_checkout_platform.py` | 7 | 0 | 0 |
| `deployments/metrics-platform/tests/test_platform_diff_lake.py` | 1 | 0 | 0 |
| `tests/test_grade.py` | 56 | 0 | 0 |
| `tests/test_reference_check.py` + `.../test_reference_check_lake.py` | 3 + 12 | 0 | 0 |
| The other nine files | 117 | 0 | 0 |

`make test` on the branch: `208 passed, 1 warning in 54.82s`, exit 0. Merged with today's `main` (`d7fc4dc`, with #67) in a temporary copy: no conflict, `296 passed, 1 warning in 62.96s`, exit 0. Nothing skipped.

## Acceptance criteria

| Criterion | | Evidence |
|---|---|---|
| Real commits `e0fe005` to `047ce09` | ✅ | "What I ran" 1: 0 metrics added or removed, 15 new owners, 4 teams, ADR-0010, same rows for 11 metrics. By hand, not in `make test` |
| Made-up manifests | ✅ | `tests/test_platform_diff.py::test_metrics_added_removed_and_changed`, `::test_equal_manifests_give_an_empty_report` |
| Same commit prints "Up to date", builds nothing | ✅ | `::test_the_pinned_commit_is_up_to_date_and_builds_nothing` (three ways) |
| Nothing added to metrics-platform | ✅ | The change touches this repo only |
| One run by hand after the merge | after merge | Can't be tried before. Its two halves work: "What I ran" 2 and 4 |

## What I ran

**1. The issue's real commits**, on the two lakes in the worktree, with 11 made-up evals (one per revenue metric, by month):

```
Wrote data/platform-diff.md: e0fe005 to 047ce09
15 x "- changed: `<metric>`", each only `config.meta.owner`: `"ajay"` -> a team
- team added: `finance`, `growth`, `product`, `sales`
- added: `docs/adr/0010-team-owners.md`
no section of failed or different references
```

**2. The default run**, with both lakes built from nothing, on the merge with `main`: 2 min 46 s.

```
Wrote data/platform-diff.md: 047ce09 to 70671bd
- changed: `docs/adr/0009-experiment-results.md`
- added: `docs/adr/0011-reviews-as-reviewer-bot.md`
```

`git status` was clean afterwards.

**3. A real difference.** In my own copy I doubled `credits_eur` in the new manifest and put Markdown, a mention and HTML in a description. With ten made-up evals:

```
References that no longer work: `cert` (Net Revenue is certified), `gone` (unknown_metric)
References with a different result: `ask`, `bycountry` (3 of 12 rows), `nov`, `two` (only its credits query)
Not listed, rightly: `bill` and `filt` (don't use credits), `mrr`
Evals to read again: `rule1` names `credits`
Metrics changed: `credits`, `net_revenue` (through its measure), `refunds` (label, description)
```

Net revenue fell by 166.59, the sum of credits (51.25 + 80.88 + 34.46). All platform text stayed in code spans.

**4. The workflow's shell steps**, taken from the file, run with `bash -e`, a local bare repo and a stand-in `gh`:

| Case | Result |
|---|---|
| Nothing left over | Branch with one changed line, pull request opened |
| Pull request open | Stops, branch untouched |
| Branch left from a closed pull request | Deleted, then opened anew |
| Branch with a commit no pull request holds | Exit 1, branch untouched |
| Setting off | Exit 1, names the setting, no branch left |
| No report | "Up to date." |

**5. Safety of `make platform-diff`:** a build that fails gives exit 1 and no report. A `platform-next` folder it didn't make stops it, with the files untouched. `TO='$(touch /tmp/pwn)'` and a quote with a `;` are refused and run nothing.

**6. 24 mutations:** 16 made a test fail, 8 didn't (finding 5).

**7. A time limit that runs out:** `subprocess.run(["make", ...], timeout=1)` raised, and make's child still wrote its file 5 seconds later (finding 3).

## Findings

No must-fix.

1. **[suggestion]** `.github/workflows/platform-sync.yml:20`: `GH_TOKEN` is set for the whole job, and `actions/checkout` also stores the token. So `make platform-diff` runs metrics-platform's install and build, with all its packages, next to a token that can write here. Set `GH_TOKEN` only on the two steps that use `gh`, use `persist-credentials: false`, and run `gh auth setup-git` before the push.
2. **[suggestion]** `AGENTS.md:111`: "Ajay approves the changed evals and merges" can't be done as written. `main` requires `harness/review` as well as `test`, and nobody can bypass it. Say that the pull request also needs a harness review and its approval.
3. **[suggestion]** `packages/evals/platform_diff.py:32`: the issue doesn't ask for the six time limits here, in `platform.py` and in `checkout_platform.py`. When one runs out, only `make` is stopped: dbt goes on writing to the lake. The error is a `TimeoutExpired`, which nothing catches, so a Python traceback; `RUN_TIMEOUT` brings that to `make eval` too. The outer limit (3600 s) is also shorter than the inner ones together. The workflow already stops after 45 minutes. Remove them.
4. **[suggestion]** `.github/workflows/platform-sync.yml:67`: a commit pushed between reading the branch's tip and deleting it is lost. The gap is seconds. `git push --force-with-lease="$BRANCH:$tip" origin ":$BRANCH"` deletes only the tip that was checked.
5. **[suggestion]** `tests/test_platform_diff.py:76`: these can break with all tests green: a measure's table and its date (also the default date of its model), a model whose primary entity comes from its `entities`, a decision record that was changed rather than added, longest path first, two rows of one result matching the same row, a result cut off on one side only, and a query that fails on both lakes. The first two matter most: a changed date changes the numbers.
6. **[suggestion]** `packages/evals/platform_diff.py:35`: each value is cut at 500 characters, so a change after that shows the same text on both sides. I tried it. The longest description today has 257 characters. Raise the limit, or cut around the first difference.

**What could go:** the time limits (finding 3). The size limit, the code spans and the replaced paths are a few lines each and do real work.

## Not checked

- The workflow on GitHub, the setting, and the held CI run: only possible after the merge.
- Two runs at once: read only. `concurrency` lets one wait for the other, which then finds the open pull request.
- A lake built just before midnight and its pair just after: the two would differ by a day. The Monday run is at 06:00.
