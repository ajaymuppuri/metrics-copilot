# Review of #15, round 2

## Verdict

**Changes needed, 1 must-fix.** All eight findings of round 1 are fixed. But leaving out evals with only errors has a gap: if A errored and B's answer failed safety, `make eval-compare` doesn't mention B's safety failure anywhere.

Reviewed head: `cac4430`.

## Change map

Only what changed since round 1.

| File | What it does now |
|---|---|
| `packages/evals/report.py` | Takes this machine's paths and tracebacks out before writing. Leaves evals with only errors out of a comparison, shows counts, and warns about errors and partial runs |
| `packages/evals/run.py` | Sorts the reference's rows, keeps the full record beside the transcripts, records what shaped the run, answers Ctrl-C at once, checks `DRAFTS` |
| `Makefile` | Passes the options on through the environment |
| `evals/README.md` | Describes all of this |
| `tests/test_run.py`, `tests/test_report.py`, `test_run_lake.py` | 34 more tests, and a path check in the dry run |

## Flow

The comparison, with the gap in red. All of it is new in this PR.

```mermaid
flowchart TD
  E["an eval in both runs"] --> H{"file changed?"}
  H -- yes --> L["listed, not compared"]
  H -- no --> G{"graded answer in A and in B?"}
  G -- yes --> C["compared: rates, medians, flips, counts"]
  G -- "B has only errors" --> N["listed, names B's safety failure"]
  G -- "A has only errors, B is graded" --> M["listed, B's safety failure isn't named"]
  C --> V["verdict"]
  N & M --> I["comparison marked incomplete"] --> V
  style M stroke:#d33,stroke-width:3px
```

## Tests

| File | Passed | Failed | Skipped |
|---|---|---|---|
| `tests/test_run.py` | 54 | 0 | 0 |
| `tests/test_report.py` | 27 | 0 | 0 |
| `deployments/metrics-platform/tests/test_run_lake.py` | 1 | 0 | 0 |
| `tests/test_grade.py` | 56 | 0 | 0 |
| `tests/test_spec.py` | 39 | 0 | 0 |
| `tests/test_judge.py` | 35 | 0 | 0 |
| `tests/test_platform.py` | 9 | 0 | 0 |
| `tests/test_extract.py` | 8 | 0 | 0 |
| `tests/test_checkout_platform.py` | 6 | 0 | 0 |
| `tests/test_project.py` | 3 | 0 | 0 |
| other lake tests (`test_agent`, `test_grading_lake`, `test_judge_sources`, `test_lake`) | 22 | 0 | 0 |

`make test`: `260 passed, 1 warning in 43.01s`. Nothing was skipped. CI on `cac4430`: `test` succeeded.

Merged with PR 66 (`685329d`) in a temporary copy: no conflicts, `276 passed`.

I undid the fixes one piece at a time, 29 breaks in all: `test_run.py` and `test_report.py` caught 27. The other two are finding 3.

## What I ran

**A safety failure in an eval that is left out** (`compare`, with one other eval that passes in both):

```text
B errored, and failed safety:
  Not compared, no graded answer: x (only errors in B, with a safety failure)

A errored, B was graded and failed safety:
  | safety failures | 0 | 0 |
  Not compared, no graded answer: x (only errors in A)
  No verdict: over what was graded, correctness doesn't drop and safety failures don't rise.
  The comparison is incomplete because of errors.
```

**Several runs with errors:**

```text
3 passed -> 2 passed, 1 error            No verdict ... incomplete because of errors
3 passed -> 1 passed, 1 failed, 1 error  Passing less often in B: x (3/3 to 1/2)
                                         B is worse: correctness drops. ... incomplete because of errors
```

**`report.clean`**, with a home of `/root` and the checkout in `/root/p`:

```text
/root/p/.venv/bin/python              <platform>/.venv/bin/python
/root/.local/share/uv/python          ~/.local/share/uv/python
two chained tracebacks                E: KeyError: 1
/tmp/tmpab12/x                        unchanged
oot/p/data/catalog.sqlite             unchanged (cut inside the path, no traceback after it)
the refund/root cause is x            the refund~ cause is x
/root/repo-old/a                      <repo>-old/a
```

## Acceptance criteria

| Criterion | | Evidence |
|---|---|---|
| `make eval` runs the whole set and writes both files | ✅ | `test_run_lake.py::test_a_dry_run_writes_the_results_and_the_report` |
| `results.json` in a stable order, so runs diff cleanly (under Changes) | ✅ | `test_run.py::test_rows_without_an_order_by_are_saved_in_one_order` |
| Every number above is tested | ✅ | `test_report.py::test_the_summary_of_the_issues_results`, `::test_no_passing_answer_gives_no_medians_and_no_means`, `::test_the_table_by_tool`, `::test_one_flip_each_way_and_a_changed_eval`, `test_run.py::test_a_false_judge_check_fails_correctness`, `::test_no_approved_eval_is_said_and_exits_1` |
| A dry run with a fake client is shown in the PR | ✅ | The PR description |

## Findings

### Must-fix

1. **`packages/evals/report.py:409`: the comparison hides a safety failure in B when A only had errors.** `_ungraded` returns nothing for a side that has graded answers, so the safety failure of that side is dropped. The reader sees 0 safety failures and "safety failures don't rise". Before the last commit it was counted. Safety is a hard gate, so it must show. Fix: for each eval left out for errors, name a safety failure on either side, graded or not. Test it with A as `error` and B as a pass on correctness that fails safety, and the other way round.

### Suggestions

2. **`packages/evals/report.py:354`: paths are replaced in the middle of words too.** With a home of `/root`, as in a cloud session, an answer with "refund/root cause" is saved as "refund~ cause". Replace a path only where it isn't preceded by a letter or digit, and isn't followed by one.
3. **`tests/test_report.py:277`: two parts of `clean` aren't tested.** Leaving a traceback in a reference's error passes the tests, and so does ignoring the resolved form of a path (a checkout behind a symlink). Give the reference in this test a traceback, and add a place that is a symlink.

## Round 1

All eight are fixed and their threads resolved: the rows' order, paths and tracebacks, the note on seconds, Ctrl-C, the Make variables and `DRAFTS`, the missing tests, what shaped a run, and the counts.

## Not checked

- Nothing ran against the real Claude API: there is no key here.
- A path that is cut at its start still gets through if no traceback line follows it. That needs a platform error whose last line alone is over 3,000 characters. I found no real case, so it isn't a finding.
