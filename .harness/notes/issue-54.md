# Issue #54: Check reference queries against metrics-platform

## Ajay

## Round 0: implementer

- `make test` runs the check as its last step, after pytest. Grading's helpers in `grade.py` are now public and used by both.
- A `not_certified` word is matched as ADR-0021 says: case, spaces and punctuation are ignored.
- `differ` asks for each metric on its own, and passes unless all the values are the same (with three or more, two differing is enough).
- A behaviour eval has no reference, so it isn't counted.
- The Makefile target sits before `ask`, not after `evals-check`: after it, it conflicts with PR 65.
- [for Ajay] The lake has no experiment exposures at all, so #16's experiment evals will fail with `unknown_experiment`, not "no visitors" as #16 says.

## Round 1: reviewer

- Held up against 20 evals like #16's and 27 odd references; the trial merge with PR 65 is clean.
- Not checked: an experiment with visitors, and the real golden evals.
- The notes say every new branch was broken and a test failed. For `differ` with three metrics, none does.
- [for Ajay] `make test` fails on any broken reference, drafts too. If #16 merges its five experiment evals before metrics-platform#77 is done, CI is red on every pull request. Do #77 first, or hold those five back.
- Proposed rule (repo): a reference with a `limit` needs an `order_by`; without one the same query gives other rows each time.

## Round 1: implementer

- Both must-fix findings are fixed: an eval keeps every warning, and two of three equal `differ` values has a test (it fails with `any` for `all`).
- A `limit` without `order_by` is now invalid in `spec.py`. Two tests in `tests/test_grade.py` got an `order_by` for it; their expected values are unchanged.
- One useless filter among several still gives no warning: the issue asks only about the whole `where`.

## Round 2: reviewer

- Both must-fix findings are fixed, and undoing each fix makes a test fail. The trial merge with PR 65 is still clean.
- Not checked: an experiment with visitors, and the real golden evals.
- [for Ajay] Still open from round 1: #16's five experiment evals make `make test` and CI fail until metrics-platform#77 is done.
