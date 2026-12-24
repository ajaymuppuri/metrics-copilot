# Issue #11: Eval format, loader and draft/approved status

## Ajay

## Round 0: implementer

- `reference` takes every argument of `run_metric_query`, `order_by` and `limit` too, so "top 3 countries" can be written.
- Every file in the two folders is checked, not only `*.yaml`: a `.yml` file would otherwise be skipped without a word. Dotfiles are ignored (`.gitkeep` keeps the empty folders).
- After loading, `reference` is always a list (a single query is a list of one), so #13 and #54 handle one shape. Each query has a `kind`.
- The new root `evals/` folder makes ruff count the `evals` package as first-party, hence the blank line in `tests/test_platform.py`.
- A key written twice in one file isn't an error: PyYAML keeps the last one. The issue doesn't ask, so nothing checks it.
- `.github/workflows/ci.yml` also hashes `packages/evals/platform.py` in the cache key (PR #58's review).
