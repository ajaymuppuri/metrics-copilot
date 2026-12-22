# Issue #9: Python project, tests and CI (Phase 0 1/10)

## Ajay

## Round 0: implementer

- `scripts/check_links.py` changed only because the new ruff check and format asked for it (`re.DOTALL`, one wrapped line). Behaviour is the same.
- `make install` expects uv to be there already; it doesn't download it. CI gets it from `astral-sh/setup-uv`.
- Checked by hand: an unformatted Python file makes `make lint` exit non-zero.
- [for Ajay] `readme-packages.yml` is copied as is. On `main` it pushes straight to the branch, which the "pull requests required" ruleset would reject; on a PR, a commit it pushes with `GITHUB_TOKEN` starts no CI run, so the required checks would be missing on the new head. Neither happens if `make readme` is run in the PR that changes dependencies (`make test` fails if it wasn't).
- [for Ajay] `make install` in a worktree installs the shared git hook with that worktree's `.venv`. After the worktree is removed, commits in the main checkout can say `pre-commit` isn't found until `make install` runs there again. I did not run it in this worktree.

## Round 1: reviewer

- [for Ajay] `main` isn't protected right now. The ruleset named `main` is active, but its list of target branches is empty, so GitHub applies no rules to `main`; it also has no "pull requests required" rule. So the round 0 note is wrong: a push from `readme-packages.yml` to `main` would go through, and `test` and `harness/review` don't block merges. To fix it, add the default branch as a target in the ruleset's settings.
- `make install` in a worktree that is later removed does break commits elsewhere (reproduced in a clone).
- Proposed rule (repo): a reviewer or implementer in a worktree runs `uv sync --frozen`, not `make install`, so the shared git hook stays on the main checkout.
