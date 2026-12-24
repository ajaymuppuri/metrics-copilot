# Issue #54: Check reference queries against metrics-platform

## Ajay

## Round 0: implementer

- `make test` runs the check as its last step, after pytest. Grading's helpers in `grade.py` are now public and used by both.
- A `not_certified` word is matched as ADR-0021 says: case, spaces and punctuation are ignored.
- `differ` asks for each metric on its own, and passes unless all the values are the same (with three or more, two differing is enough).
- A behaviour eval has no reference, so it isn't counted.
- The Makefile target sits before `ask`, not after `evals-check`: after it, it conflicts with PR 65.
- [for Ajay] The lake has no experiment exposures at all, so #16's experiment evals will fail with `unknown_experiment`, not "no visitors" as #16 says.
