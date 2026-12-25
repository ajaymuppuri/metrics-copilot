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
