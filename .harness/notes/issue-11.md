# Issue #11: Eval format, loader and draft/approved status

## Ajay

## Round 0: implementer

- `reference` takes every argument of `run_metric_query`, `order_by` and `limit` too, so "top 3 countries" can be written.
- Every file in the two folders is checked, not only `*.yaml`: a `.yml` file would otherwise be skipped without a word. Dotfiles are ignored (`.gitkeep` keeps the empty folders).
- After loading, `reference` is always a list (a single query is a list of one), so #13 and #54 handle one shape. Each query has a `kind`.
- The new root `evals/` folder makes ruff count the `evals` package as first-party, hence the blank line in `tests/test_platform.py`.
- A key written twice in one file isn't an error: PyYAML keeps the last one. The issue doesn't ask, so nothing checks it.
- `.github/workflows/ci.yml` also hashes `packages/evals/platform.py` in the cache key (PR #58's review).

## Round 1: reviewer

- The repeated key is a must-fix: with `reference:` written twice, the "two kinds" the issue rejects load, and a second `status:` can turn a draft into an approved eval.
- Eight of #16's evals, covering all five kinds, load, and the four metric references run on the lake straight from the model.
- Not checked: the experiment references, because the lake has no visitors yet (metrics-platform#77).
- Proposed rule (repo): read hand-written YAML that decides a grade with a loader that rejects repeated keys.

## Round 1: implementer

- Took the must-fix: eval files are read with a `SafeLoader` subclass that rejects a repeated key, at any depth. This replaces round 0's "a key written twice isn't an error".
- Took both suggestions: a `where` example in `evals/README.md`, and a test that `differ` needs two metrics.

## Round 2: reviewer

- All three findings of round 1 are fixed. Repeated keys are rejected at every depth, and YAML merges (`<<`) still load.
- The `where` in `evals/README.md` runs on the lake as written.
- Still not checked: the experiment references (metrics-platform#77).

## Round 3: reviewer

- The enums change no result: 6,176 generated files give the same errors, counts and values with the old and the new code.
- One suggestion: `yaml.safe_dump(eval.model_dump())` now fails. Nothing writes evals yet; `use_enum_values=True` or `model_dump(mode="json")` avoids it.
