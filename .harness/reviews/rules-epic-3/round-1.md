# Review: PR #86, rules learned in Phases 0 and 1, round 1

Reviewed `4a6ef94b1443456ae4a1105ee09654699c48ee39`.

## Verdict

**Changes needed, 2 must-fix.** Every rule has a source, but two say more than it does, and so contradict a settled decision or this same file. Both are fixed by narrowing one sentence.

## Change map

| File | What it does now |
|---|---|
| `AGENTS.md` | New section "Learned from past reviews" (8 bullets), and one sentence on worktrees on Ajay's Mac under "Git" |

## Flow

```mermaid
flowchart LR
  N[".harness/notes: 'Proposed rule' lines"] --> S["AGENTS.md: Learned from past reviews (new)"]
  N -->|"worktree rule, #9"| G["AGENTS.md: Git, worktree sentence (new)"]
  N -->|"limit needs order_by, #54"| C["left out: spec.py enforces it"]
  S --> A["every agent session"]
  G --> A
```

## Where each rule comes from

Sources are in `.harness/notes/`. No review file or PR comment holds a further `Proposed rule` line.

| Rule | Source | Same meaning? |
|---|---|---|
| Try `get_context` and glossary changes on every golden question | `issue-23.md` | ✅ |
| A word said twice; two teams named | `issue-50.md`, rounds 2 and 3 | ✅ |
| Overriding a glossary choice drops or replaces its text | `issue-50.md`, round 1 | ✅ |
| The likely wrong reading gives other rows | `issue-16.md` | ✅ |
| Chargebacks count on the card payment's date | `issue-51.md` | ✅ also in the metrics-platform summary |
| Assert every field of the prompt | `issue-14.md` | ✅ |
| No deployment metric in a prompt in `packages/` | `issue-13.md` | ✅ drops where the wording comes from instead (finding 3) |
| One more and one fewer | `issue-13.md` | ✅ |
| A report names the safety failures it leaves out | `issue-15.md` | ✅ |
| No machine paths in committed files | `issue-15.md` | ✅ |
| "Finished" stamp deleted first, written last | `issue-10.md` | ✅ |
| Delete only what the script can prove it made | `issue-10.md` | ✅ |
| Reject repeated YAML keys | `issue-11.md` | ✅ |
| Read a table's columns from the lake | `issue-55.md` | ❌ the source is about reports and checks (finding 2) |
| Every call has a time limit | `issue-12.md` | ❌ true to its line, but #55 later decided otherwise for builds (finding 1) |
| No write token for metrics-platform's code | `issue-55.md` | ✅ |
| Test each sign-in and used-up state | `evals-on-plan.md`, a `Proposed rule (harness)` | ✅ |
| `uv sync --frozen` in a worktree | `issue-9.md` | ✅ |

Left out:

- `issue-54.md`, "a reference with a `limit` needs an `order_by`": doesn't matter, `packages/evals/spec.py:84` rejects such a file.
- `evals-on-plan.md`, check `claude -p` flags against a localhost stand-in: a `Proposed rule (harness)`, not one for this repo.

## Tests

| Part | Passed | Failed | Skipped |
|---|---|---|---|
| `tests/` | 351 (192 + 159) | 0 | 0 |
| `deployments/metrics-platform/tests/` | 122 (45 + 77) | 0 | 0 |
| References | 24, and 1 rule | 0 | 0 |
| Lint, README package table | pass | | |

473 tests, as the description says. The parts of `make test` ran at the same time, through a script, not as one `make test`. Results are per folder, not per file: the PR changes no code or test.

## What I ran

```text
$ grep -rn "Proposed rule" .harness
19 repo lines (all in notes), 2 harness lines (evals-on-plan.md)

$ grep -rnE "subprocess\.|timeout|ClientSession|call_tool" packages scripts --include='*.py'
limits only in packages/evals/claude.py (and agent.py, which passes one on)

$ python -c "inspect.signature(ClientSession.__init__)"
read_timeout_seconds: 'float | None' = None

$ gh api repos/ajaymuppuri/metrics-copilot/actions/permissions/workflow
default_workflow_permissions: read
```

## Checks

| Check | | Evidence |
|---|---|---|
| Each rule is true and has a source | ❌ | Table above, findings 1 and 2 |
| No contradiction with AGENTS.md, the decision records or the code | ❌ | Findings 1 and 2; today's code under "Outside this PR" |
| Clear, short, no duplicates | ✅ | None repeats "When planning" or "When reviewing"; one repeat elsewhere (finding 4) |
| The approve and merge rule is unchanged | ✅ | `git diff origin/main...HEAD` |
| The PR description is accurate | ✅ | 473 tests, 24 references, lint; one addition suggested (finding 5) |

## Findings

1. **[must-fix]** `AGENTS.md:102`, "every call has a time limit". PR #68 (#55) had six such limits, on builds and on calls into the checkout, and its review had them removed: when one runs out only `make` stops, and dbt goes on writing to the lake. An agent that follows this rule puts them back. Proposed: "**Other programs:** a call to Claude or an MCP server has a time limit, and a test that it ends when the other side hangs. Don't put one on `make`: dbt would go on writing to the lake."
2. **[must-fix]** `AGENTS.md:101`, "Read a table's columns from the lake". The source limits it to a report or check. As written it contradicts "`make graph` ... gets a column node for each column the dbt YAML lists" further down, and `packages/copilot/ingest/dbt.py:100`. Proposed: "A report or check that lists a table's columns reads them from the lake: dbt's manifest has only the ones declared in YAML."
3. **[suggestion]** `AGENTS.md:98`: say what to do instead, as the source does. Proposed: "A prompt in `packages/` names no metric of a deployment: its wording comes from the deployment or the platform's synonyms."
4. **[suggestion]** `AGENTS.md:183`: "How to run it for review" already gives `uv sync --frozen` with the same reason. Proposed: "On Ajay's Mac, worktrees go in `~/code/worktrees/<repo>/<issue>`; set one up [as for a review](#how-to-run-it-for-review), not with `make install`."
5. **[suggestion]** PR description: name the `limit` and `order_by` rule that was left out, and why.

### Outside this PR: today's code against the rules

Suggestions for later, not for this PR:

- `packages/evals/extract.py:32-35` names four experiment metrics of metrics-platform in a prompt. Known since #13, round 2.
- `packages/copilot/server.py:227` opens its `ClientSession` without `read_timeout_seconds`, whose default is no limit, so the copilot itself never gives up on a platform server that hangs. `make eval` and `make ask` are covered by Claude Code's own limit. Read from the code, not tried.
- `packages/evals/judge.py:267` reads `tests/judge_cases.yaml` with `safe_load`, which keeps the last of a repeated key. It decides `make judge-check`, not an eval's grade.

## Not checked

- Whether agents follow the rules.
- That worktrees belong in `~/code/worktrees/<repo>/<issue>`: no note or review says so. This PR's own worktree is there.
- `make eval`, `make ask` and `make judge-check` were not run, as told.
