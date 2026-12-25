# Review of #55, round 2

## Verdict

**Passed, 0 must-fix. Not an approval yet: that waits for Ajay's OK.** All six suggestions from round 1 are settled and the fixes broke nothing. No new findings.

Reviewed head: `812231c`. Scope: the changes since `ecd52a7`, without the merge of `main`.

## Change map

| File | What changed since round 1 |
|---|---|
| `.github/workflows/platform-sync.yml` | The build step gets no token; the leftover branch is deleted only at the commit that was checked |
| `packages/evals/platform_diff.py`, `packages/evals/platform.py`, `scripts/checkout_platform.py` | Time limits removed; a value is cut at 5,000 characters instead of 500 |
| `tests/test_platform_diff.py` | One new test: a measure's table and date |
| `AGENTS.md` | Says that a sync pull request needs a green `harness/review` too |

## Flow

Where the token is, which is what changed:

```mermaid
flowchart LR
  A["checkout, stores no token"] --> B["look for an open PR (token)"]
  B --> C["make platform-diff: runs metrics-platform's code, no token"]
  C --> D["gh auth setup-git, push, open the PR (token)"]
  D -- "leftover branch moved since the check" --> X["delete refused, run fails"]
```

## Tests

| File | Passed | Failed | Skipped |
|---|---|---|---|
| `tests/test_platform_diff.py` | 13 | 0 | 0 |
| `tests/test_checkout_platform.py` | 7 | 0 | 0 |
| `deployments/metrics-platform/tests/test_platform_diff_lake.py` | 1 | 0 | 0 |
| All others | 276 | 0 | 0 |

`make test`: `297 passed, 7 warnings in 50.46s`, exit 0.

CI on `812231c` is red, but not from this change: `setup-uv` got `503 Backend.max_conn reached` while looking up uv's version, before any of this repo's code ran. The push of this report starts it again.

## Round 1's suggestions

| # | | Evidence |
|---|---|---|
| 1. Token next to the build | ✅ | Only the two `gh` steps have `GH_TOKEN`. "What I ran" 1 |
| 2. `AGENTS.md`, merging | ✅ | Step 4 matches what `main` requires |
| 3. Time limits | ✅ | All six gone, no leftover use. The workflow still stops after 45 minutes |
| 4. Delete of a moved branch | ✅ | "What I ran" 2 |
| 5. Tests | ✅ | The two that change numbers are covered. "What I ran" 3. The rest is left out on purpose, which is fine |
| 6. Cut values | ✅ | 5,000 characters; the longest description was 257 in round 1 |

**Can metrics-platform's code still tamper with the push step?** Yes, as both run on one machine, and that is acceptable. It is Ajay's own repo, its packages are locked, the token covers this repo only and ends with the job, `main` is protected, and Ajay merges the result. Two jobs would close it, for more workflow than the risk is worth.

## Acceptance criteria

As in round 1: nothing changed that touches their evidence, except that the tests ran again.

| Criterion | | Evidence |
|---|---|---|
| Real commits `e0fe005` to `047ce09` | ✅ | Round 1, "What I ran" 1; not run again |
| Made-up manifests | ✅ | `tests/test_platform_diff.py::test_metrics_added_removed_and_changed`, `::test_equal_manifests_give_an_empty_report` |
| Same commit prints "Up to date", builds nothing | ✅ | `::test_the_pinned_commit_is_up_to_date_and_builds_nothing` |
| Nothing added to metrics-platform | ✅ | The change touches this repo only |
| One run by hand after the merge | after merge | Can't be tried before |

## What I ran

**1. Git gets the token from `gh`**, in an empty home folder with a made-up `GH_TOKEN`:

```
gh auth setup-git      -> exit 0
git credential fill    -> username=x-access-token, password=<the made-up token>
```

The whole last step, taken from the file, with `bash -e`, a local bare repo and a stand-in `gh`:

| Case | Result |
|---|---|
| Nothing left over | Branch pushed, pull request opened |
| Branch left from a closed pull request | Deleted, then opened anew |
| Branch with a commit no pull request holds | Exit 1, branch untouched |
| Setting off | Exit 1, names the setting, no branch left |

**2. The delete**, against a local bare repo:

```
branch moved since the check: ! [rejected] (delete) -> sync/m (stale info), exit 1, branch kept
branch as checked, no tracking ref in the clone: - [deleted] sync/m, exit 0
```

**3. Breaking the code.** Without the measure's table, without the model's default date, and with only the default date: each time `test_a_measures_table_and_date` fails, and only that one.

## Findings

None.

## Not checked

- The workflow on GitHub, with its real token: only possible after the merge.
- Both lake builds were not run again. The change there only removes `timeout=`.
