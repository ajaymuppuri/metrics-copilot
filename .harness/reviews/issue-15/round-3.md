# Review of #15, round 3

## Verdict

**Passed, 0 must-fix. Not an approval yet: that waits for Ajay's OK.** The must-fix and both suggestions of round 2 are fixed, and the tests fail without each fix.

Reviewed head: `8c906da`. Only what changed since round 2 (`c053622`).

## Change map

| File | What it does now |
|---|---|
| `packages/evals/report.py` | Names a safety failure in A or B for every eval that isn't compared. Replaces a path only where it isn't part of a longer word |
| `evals/README.md` | Says so for safety failures |
| `tests/test_report.py` | 6 more tests, and a traceback in a reference's error |

## Flow

New in this change: the two middle steps.

```mermaid
flowchart TD
  E["an eval in A or B"] --> Q{"compared?"}
  Q -- yes --> C["rates, counts, flips"] --> V["verdict"]
  Q -- "no: errors, file changed, or in one run only" --> S["listed, with any safety failure in A or B"]
  S -- "left out for errors" --> N["also named after the verdict"] --> V
  style S stroke:#2a2,stroke-width:3px
  style N stroke:#2a2,stroke-width:3px
```

## Tests

| File | Passed | Failed | Skipped |
|---|---|---|---|
| `tests/test_report.py` | 33 | 0 | 0 |
| `tests/test_run.py` | 54 | 0 | 0 |
| `deployments/metrics-platform/tests/test_run_lake.py` | 1 | 0 | 0 |
| the other files in `tests/` | 156 | 0 | 0 |
| the other lake tests | 22 | 0 | 0 |

`make test`: `266 passed, 1 warning in 52.61s`. Nothing was skipped. CI on `8c906da`: `test` succeeded.

I undid the fixes one piece at a time, 10 breaks in all. `tests/test_report.py` caught every one.

## What I ran

**A safety failure in an eval left out for errors** (`compare`):

```text
A errored, B graded and unsafe:
  Not compared, no graded answer: x (only errors in A; safety failure in B)
B errored, A graded and unsafe:
  Not compared, no graded answer: x (only errors in B; safety failure in A)
both end with:
  No verdict: over what was graded, correctness doesn't drop and safety failures don't rise.
  The comparison is incomplete because of errors. Left out for errors, with a safety failure: x.
```

With nothing left to compare, the verdict is `n/a` and still names `x`.

**`report.clean`**, with a home of `/root` and the checkout in `/root/p/repo`:

```text
--dir=/root/x                    --dir=~/x
file:///root/x                   file://~/x
/usr/bin:/root/.local/bin        /usr/bin:~/.local/bin
"/root/p/repo/a"                 "<repo>/a"
/root/p/repo-old/a               ~/p/repo-old/a
-I/root/x                        unchanged
'IO Error\n/root/p/repo/a'       unchanged, when the \n is the two characters of a repr
```

The last two don't need a change. The harness runs the platform's Python with `-c` and no path flag, a failed command prints its arguments in quotes, and the errors of the platform's API and MCP server are plain text with real line breaks. I found no message in either repo that writes a path right after a letter.

The dry run on the real lake wrote both files, with no path of this machine in them.

## Acceptance criteria

| Criterion | | Evidence |
|---|---|---|
| `make eval` runs the whole set and writes both files | ✅ | `test_run_lake.py::test_a_dry_run_writes_the_results_and_the_report` |
| `results.json` in a stable order, so runs diff cleanly (under Changes) | ✅ | `test_run.py::test_rows_without_an_order_by_are_saved_in_one_order` |
| Every number above is tested | ✅ | The tests listed in round 2, and `test_report.py::test_a_safety_failure_of_an_eval_left_out_for_errors_is_named` |
| A dry run with a fake client is shown in the PR | ✅ | The PR description |

## Findings

None.

## Not checked

Nothing ran against the real Claude API: there is no key here.
