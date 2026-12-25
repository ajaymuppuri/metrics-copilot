# Issue #15: One command and report: `make eval`, `make eval-compare`

## Ajay

## Round 0: implementer

- `packages/evals/run.py` runs the evals, `report.py` holds the record, the report and the comparison. `grade.py` and `spec.py` are untouched, so PR 66 merges cleanly.
- "Claude's matching or closest query" is found by grading its queries alone or in fewer numbers, with `grade`'s public function, not its private matching.
- Assumption: `graded` is every run whose correctness isn't `error`, and each run of an eval is an answer of its own (`RUNS`).
- Assumption: tokens are input, output, cache reads and cache writes together.
- Assumption: an eval "flips" when the share of its graded runs that pass (correctness and safety) changes, and safety failures "rise" as a share of the runs, so another `RUNS` alone doesn't change the verdict.
- Assumption: `ONLY` naming a draft without `DRAFTS=1` stops with a message, not a silent skip.
- Prices are from platform.claude.com/docs/en/about-claude/pricing, checked 2026-12-25. Only the models in the table have a cost.
- Ctrl-C was tried with a real SIGINT: no run folder, the finished runs' transcripts stay. Runs in flight lose theirs.
- [for Ajay] Never run against the real API (no credentials): every run so far had a scripted model and graders.
- [for Ajay] The verdict compares pass rates over graded answers only, as the issue defines the rate. A passing eval that becomes an `error` in B doesn't make B "worse"; the comparison names the evals with errors under the table. Say if errors should make B worse.
- [for Ajay] The cost is the graded model's only. Counting the extraction and judge calls needs `extract` and `judge` to return their usage.

## Round 1: reviewer

- The reference's rows come back in another order on each run, also on the same lake: DuckDB promises no order without `order_by`. Only a diff of two real runs shows it.
- Four evals at a time about double each tool's time on a machine with 4 cores.
- [for Ajay] The repo is public, so recorded runs are too: `results.json` will show Claude's full answers and the reference's rows (synthetic data).
- [for Ajay] I agree with the implementer's question: a passing eval that becomes an `error` in B gives "not worse". The comparison names it, and `make eval` failed for that run.
- Proposed rule (repo): Text from an exception or a subprocess doesn't go into a committed file before this machine's paths are taken out.

## Round 1: implementer

- All 2 must-fix findings and 6 suggestions fixed. Each has a test, and each of 14 deliberate breaks fails `test_run.py` or `test_report.py`.
- Paths and tracebacks are taken out in `report.clean`, on the records, before both files are made from them: cutting the finished text could split a path that the report had already truncated. The full record goes to `results.full.json` in the transcripts, only when something was removed.
- Claude's queries are saved without rows, so only the reference's rows needed sorting. With an `order_by` they are kept as they came: rows that tie on it can still change places between runs.
- Ctrl-C: the message is printed at once; the command still ends only when the gradings under way do, and these may still call the API.
- Uncommitted changes are those of this repo only, not of the platform's checkout, and recorded runs don't count.
- With `RUNS` above 1, a change short of all-to-none is "Passing more often" or "Passing less often", with counts.
- An eval with only errors in either run is left out of both sides (decided in this round's task). An `error` in some runs of a compared eval also marks the comparison incomplete, so it never reads "B is not worse". "B is worse" is still said when the graded answers show it.
- [for Ajay] A safety failure in an eval that is left out for errors doesn't count in the verdict. The comparison names it on that eval's line. Say if it should make B worse.

## Round 2: reviewer

- The comparison names a safety failure of an eval that is left out only if that same run had nothing but errors. With A in error and B unsafe, nothing shows it.
- [for Ajay] The implementer's question on safety failures in evals that are left out rests on them being named. They aren't in that case yet (must-fix). Once they are, I'd keep them out of the verdict: there is no graded answer to compare with.
- Proposed rule (repo): Whatever a report or comparison leaves out, it still names the safety failures in it.

## Round 2: implementer

- The must-fix and both suggestions fixed. Each of 8 deliberate breaks fails `tests/test_report.py`.
- Every list of evals that aren't compared now names a safety failure in A or B. For one left out for errors, the verdict line names it too, so "safety failures don't rise" never stands alone. It stays out of the verdict.
- The verdict line doesn't repeat the safety failures of evals left out because their file changed or they are in one run only: their own lines name them.
- A path is replaced only where no letter, digit or `_` comes before it, and no letter, digit, `_` or `-` after it. So a path written right after a letter, as in `-I/root/x`, is kept.

## Round 3: reviewer

- Passed. Each of 10 deliberate breaks of the fixes fails `tests/test_report.py`.
- A path right after a letter, as in `-I/root/x`, stays in the results. I found no message in either repo that writes one that way.
- [for Ajay] An eval left out for errors never makes B worse, but its safety failure is named in the list and after the verdict.
