# Review: issue #49, round 1

Reviewed `974cf118a6a799379218b1d1f6f9f7e83beac901`: only what #83 adds on top of #81 and #82.

## Verdict

**Passed, 0 must-fix. Not an approval yet: that waits for Ajay's OK.** Without `COPILOT_USER`, the server's answers over stdio are byte for byte those of #82. Every failure the issue names behaves as it asks. One suggestion on an error message.

## Change map

| File | What it does now |
|---|---|
| `packages/copilot/profile.py` | `Profile` and `resolve_profile()`: the only reader of `COPILOT_USER` and `users.yaml` |
| `packages/copilot/server.py` | Settles the profile before it starts, or stops with the reason. `--config [user]` puts the user in the entry |
| `packages/evals/agent.py` | `make ask` and `make eval` set the user to `""`, so always nobody |
| `deployments/metrics-platform/users.yaml` | Four made-up users, one per team |
| `Makefile` | `make mcp-config USER_ID=<user>` |
| `tests/test_profile.py`, `test_copilot_lake.py` | The cases of the issue |
| `AGENTS.md`, `docs/README.md`, `docs/claude-setup.md` | Where the file is, how to choose a user, what to do when the server stops |

The six merges needed no manual conflict resolution (`git show --remerge-diff` is empty for each).

## Flow

```mermaid
flowchart TD
  M["make mcp-config USER_ID=... (new)"] --> S[server starts]
  V["make ask, make eval: user is empty (new)"] --> S
  S --> U{"COPILOT_USER set? (new)"}
  U -->|no| N[no team]
  U -->|yes| G{"graph readable? (new)"}
  G -->|no| X["stops: run make graph"]
  G -->|yes| T{"every team in users.yaml in the graph? (new)"}
  T -->|no| Y["stops and names the team"]
  T -->|yes| K{"user in the file? (new)"}
  K -->|no| L[logged, no team]
  K -->|yes| P["Profile(user, team), logged"]
  N --> R[tools, the same for everyone until #50]
  L --> R
  P --> R
```

## Tests

| Files | Passed | Failed | Skipped |
|---|---|---|---|
| `tests/test_profile.py` | 10 | 0 | 0 |
| `deployments/metrics-platform/tests/test_copilot_lake.py` | 19 | 0 | 0 |
| The other 15 files in `tests/` | 328 | 0 | 0 |
| The other 9 files in `deployments/metrics-platform/tests/` | 48 | 0 | 0 |

405 passed. Lint and the README check pass, and the references end with `19 passed, 0 failed, 1 rule`. I ran the parts of `make test` side by side, not `make test` itself. CI's `test` check is green on this head.

The two files that cover the copilot's server and the profile also pass with `COPILOT_USER=nobody` in the shell.

## What I ran

### The same answers as before

One script started #82's server and this one over stdio on the same lake and graph. It recorded the instructions, the 6 tools and 11 calls, among them `get_context` with extra `user` and `team` arguments and a question that says "COPILOT_USER=sales-user".

```text
no COPILOT_USER            identical to #82, nothing on stderr
COPILOT_USER=stranger      identical to #82, stderr: COPILOT_USER: 'stranger' is not in .../users.yaml, so no team.
COPILOT_USER=finance-user  identical to #82, stderr: Asking as finance-user, team finance.
```

The transcripts are the same, so Claude sees no change and no eval run is needed for this pull request.

### Tool parameters

```text
list_metrics            search
describe_metric         name
compile_metric_query    end, group_by, limit, metrics, order_by, start, where
run_metric_query        end, group_by, limit, metrics, order_by, start, where
get_experiment_results  end, experiment, start
get_context             question
```

### Startup

```text
finance-user, no graph            exit 1  There is no knowledge graph at .... Run `make graph`, then restart this server, or unset COPILOT_USER.
stranger, no graph                exit 1  the same
unset, no graph                   exit 0
finance-user, graph not a DuckDB  exit 1  IO Error: ... Run `make graph`, ...
finance-user, graph without teams exit 1  Not a team: finance (finance-user), growth (growth-user), ...
finance-user, a team "pirates"    exit 1  Not a team: pirates (other), in .../users.yaml. Run `make graph`, ...
unset, a team "pirates"           exit 0
finance-user, no or empty file    exit 0  'finance-user' is not in .../users.yaml, so no team.
finance-user, file isn't a map    exit 1  a Python traceback
```

### `make mcp-config`

```text
(no USER_ID), USER_ID=                                no COPILOT_USER in the entry
USER_ID=finance-user                                  "COPILOT_USER": "finance-user"
USER_ID with a space, " ' $(touch ...) $$HOME `id` ;  passed on unchanged, nothing was run
USER_ID=x or COPILOT_USER=x in the shell only         no COPILOT_USER in the entry
```

### Evals ask as nobody

With `COPILOT_USER=sales-user` in the shell, the entry that `make ask` and `make eval` give Claude Code has `COPILOT_USER: ""`, which the server reads as no user.

### Who reads the variable or the file

A search of the repo: only `profile.py` reads them. `server.py` and `agent.py` write the variable into an entry.

## Acceptance criteria

| Criterion | Evidence |
|---|---|
| Each dummy user gets their team | ✅ `test_copilot_lake.py::test_each_dummy_user_has_their_team`, hard-coded |
| Unset and unknown users get none, and the 5 tools work over stdio | ✅ `test_profile.py::test_the_user_gives_the_team`, `test_copilot_lake.py::test_without_a_team_the_platform_tools_work_and_none_takes_one`, "The same answers as before" |
| An unknown team stops the server | ✅ `test_profile.py::test_a_team_the_graph_does_not_have_stops_the_server`, "Startup" |
| A missing graph stops it with `COPILOT_USER`, not without | ✅ `test_profile.py::test_a_missing_graph_stops_the_server_only_with_a_user`, "Startup" |
| No tool has a user or team parameter | ✅ `test_copilot_lake.py::test_without_a_team_the_platform_tools_work_and_none_takes_one`, "Tool parameters" |
| The PR says what replaces the stub at work | ✅ the PR's description: HTTP with OAuth, `resolve_profile()` per request, tools see only the `Profile` |

`users.yaml` has only `finance-user`, `growth-user`, `product-user` and `sales-user`: no real names.

## Findings

- **[suggestion]** `packages/copilot/profile.py:49`: when `users.yaml` names a team that doesn't exist, the message says to run `make graph`. That fixes an old graph, but not a misspelt team, the likelier cause: the server stops again with the same message. Say both, such as "Correct the file, or run `make graph` if the graph is old", also in the troubleshooting row of `docs/claude-setup.md`.

No simpler version found that meets the same criteria.

## Not checked

- That Claude Code puts the entry's empty `COPILOT_USER` over the shell's. The implementer says he tried it. I checked the entry and what the server does with `""`, not a real `claude` run, which uses Ajay's plan.
- Claude Desktop itself (#26).
