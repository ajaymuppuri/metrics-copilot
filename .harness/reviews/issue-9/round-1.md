# Issue #9, round 1 review

Reviewed head: `027999c` (PR #57).

## Verdict

**APPROVE, 0 must-fix.** All three acceptance criteria hold: `make install && make test` passes in a fresh clone, CI is green in a job named `test`, and a stale package table fails `make test`. Three suggestions, none blocking.

## Change map

| File | What it does now |
|---|---|
| `pyproject.toml`, `uv.lock` | Python 3.12 environment, `package = false`; the 3 runtime and 3 dev dependencies the issue lists |
| `Makefile` | `install` syncs `.venv` and installs the hook; `lint` adds ruff; `test` adds the table check and pytest; new `format` and `readme` |
| `.github/workflows/ci.yml` | Installs uv, then `make install`, `make lint`, `make test`; the job is still `test` |
| `.github/workflows/readme-packages.yml` | Regenerates the README table and commits it; identical to metrics-platform's |
| `scripts/update_readme_packages.py` | Writes or checks the table; identical to metrics-platform's |
| `scripts/check_links.py` | Same behaviour; reformatted for ruff |
| `packages/evals/__init__.py` | Empty package for the eval harness |
| `tests/test_project.py` | The link check exits 0 on a good link and 1 on a broken one |
| `README.md` | Package table; says to run epic 2, not epic 1 |
| `AGENTS.md`, `docs/README.md` | New folders, commands, and "How to run it for review" |

## Flow

Everything except the link check is new.

```mermaid
flowchart TD
  I[make install] --> S[uv sync --frozen] --> H[pre-commit hook]
  H -->|each commit| L
  CI[CI job: test] --> I
  CI --> L[make lint]
  CI --> T[make test]
  T --> L
  L --> K[check_links.py] --> R[ruff check] --> F[ruff format --check]
  T --> C[README table --check] --> P[pytest]
  K & R & F & C & P -->|any failure| X[non-zero exit]
  D[uv.lock or README changes on GitHub] --> W[readme-packages.yml] -->|table stale| G[commit and push]
```

## Tests

| File | Passed | Failed | Skipped |
|---|---|---|---|
| `tests/test_project.py` | 1 | 0 | 0 |

Last line of `make test`: `1 passed in 0.07s`

## Acceptance criteria

| Criterion | | Evidence |
|---|---|---|
| In a fresh clone, `make install && make test` passes | ✅ | Ran in a new clone: exit 0 (uv already installed) |
| CI runs the same targets, in a job named `test`, and is green | ✅ | Check run `test` succeeded on `027999c`; its log shows the three `make` targets and `1 passed` |
| The README package table is generated and checked | ✅ | A hand-edited row made `make test` fail; `make readme` restored it |

## What I ran

In a throwaway clone, unless noted. uv's deprecation warnings are trimmed.

```text
$ make install && make test
pre-commit installed at .git/hooks/pre-commit
All checks passed!
30 files already formatted
README.md package table is up to date.
1 passed in 0.06s
exit 0

$ make lint          # with an unformatted packages/evals/bad.py
1 file would be reformatted, 30 files already formatted
make: *** [Makefile:27: lint] Error 1
                     # git commit of the same file was stopped by the hook

$ make test          # with one package table row edited by hand
README.md package table is out of date.
make: *** [Makefile:21: test] Error 1
$ make readme
Updated README.md package table.     # git diff is empty again

$ make lint          # with a broken link in docs/x.md
broken link: docs/x.md: nope.md
make: *** [Makefile:25: lint] Error 1

$ make lint          # with an unformatted python block in .harness/reviews/x/r.md
1 file would be reformatted, 30 files already formatted

# make install in a second worktree, remove that worktree, commit in the first checkout
`pre-commit` not found.  Did you forget to activate your virtualenv?
commit exit 1

$ uv lock --check    # in the PR's worktree
Resolved 52 packages
$ python: import anthropic, mcp, yaml, pydantic, anthropic.lib.tools.mcp
2.24.0, imports work
```

`diff` against metrics-platform: `readme-packages.yml`, `update_readme_packages.py` and `.python-version` are identical.

## Findings

No must-fix items or design questions.

1. **[suggestion] `AGENTS.md:96`**: "How to run it for review" tells every reviewer to run `make install` in a worktree. That points the shared git hook at the worktree's `.venv`, and once the worktree is removed, commits in the other checkouts fail. Reproduced above. Either use `uv sync --frozen` there, or say to run `make install` in the main checkout afterwards, as metrics-platform's `AGENTS.md` does.
2. **[suggestion] `AGENTS.md:87`**: ruff also checks Python code blocks inside Markdown, including `.harness/` reports, so a badly formatted snippet fails `make lint`. Say so in this line.
3. **[suggestion] `docs/plan.md:7`** still lists Phase 0 as "Not started", while the README now says it is being built. Change it to "In progress".

## Not checked

- The commit-and-push step of `readme-packages.yml`: the table was up to date, so CI skipped it.
- `make install` on a machine without uv in place: it stops with "No such file or directory", and the docs say uv is needed.
