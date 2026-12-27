# Round 1: PR #76, issue #22

## Verdict

**CHANGES NEEDED, 1 must-fix.** The server does what the issue asks and passes answers on byte for byte. The one must-fix is a line in the setup guide: Ctrl-C doesn't quit `make mcp`.

## Change map

| File | What it does now |
|---|---|
| `packages/copilot/server.py` | New stdio MCP server: starts the platform's own and forwards instructions, tools, results and errors; if it is gone, every tool answers `platform_unavailable`. `--config` prints the Claude Desktop entry |
| `packages/evals/agent.py`, `run.py` | `SERVER` choice, default `copilot`; a `platform_unavailable` answer makes the run an error; the report names the server's script |
| `packages/evals/platform.py` | `Platform.server`: the path of the platform's script |
| `Makefile` | `make mcp`, `make mcp-config`, `SERVER=` for `ask` and `eval` |
| `pyproject.toml`, `uv.lock`, `README.md` | `mcp` moves from the dev to the runtime dependencies |
| `tests/test_copilot.py`, `test_copilot_lake.py` | No platform; same answers as the platform's; a killed platform server |
| `tests/test_recording.py`, `test_run.py`, `test_run_lake.py` | The new error, the `SERVER` option, a dry run with each server |
| `docs/claude-setup.md`, `docs/README.md`, `AGENTS.md`, `evals/README.md` | Setup in Claude Desktop, and `SERVER=` |

## Flow

```mermaid
flowchart TD
    D["Claude Desktop"] --> S["NEW copilot/server.py"]
    E["make ask / make eval"] --> C{"NEW SERVER="}
    C -- "copilot (default)" --> S
    C -- "platform" --> P["platform's mcp_server"]
    S --> F{"find + start OK?"}
    F -- yes --> P
    F -- no --> U["platform_unavailable: run make connect"]
    P -- "result or tool error, unchanged" --> S
    P -- "connection closed" --> U
    U -- "in an eval, when a tool is called" --> X["run is an error, not a wrong answer"]
```

## Tests

| File | Passed | Failed | Skipped |
|---|---|---|---|
| `deployments/metrics-platform/tests/test_copilot_lake.py` | 2 | 0 | 0 |
| `deployments/metrics-platform/tests/test_run_lake.py` | 2 | 0 | 0 |
| `tests/test_copilot.py` | 3 | 0 | 0 |
| `tests/test_recording.py` | 14 | 0 | 0 |
| `tests/test_run.py` | 56 | 0 | 0 |

`77 passed in 25.53s`, and `make lint` passed. I didn't repeat the full `make test`: the coordinator reports 340 passed on this head, and CI's `test` is green on it.

## Acceptance criteria

| Criterion | | Evidence |
|---|---|---|
| Same 5 tools and schemas as the platform's | ✅ | `test_the_copilot_gives_what_the_platform_server_gives`; "Raw comparison" |
| `net_revenue` right (4,633.89 is out of date, ADR-0017) | ✅ | Same bytes as the platform's own answer: "Raw comparison" |
| `churn_rate` gives the same `unknown_metric` | ✅ | Same bytes: "Raw comparison" |
| Killing the subprocess gives the clear error | ✅ | `test_claude_desktop_can_start_it_and_is_told_when_the_platform_server_dies`; "Failures" |
| Only the protocol on stdout | ✅ | Every line in the probes parsed as JSON-RPC, warnings went to stderr |
| `SERVER=platform` still runs the baseline's setup | ✅ | `test_a_dry_run_writes_the_results_and_the_report`; "Baseline" |

## What I ran

Over real stdio with raw JSON lines, on the connected lake. Processes were started with `HOME`, `PATH=/usr/bin:/bin:/usr/sbin:/sbin` and `METRICS_PLATFORM_DIR` only, from `/`. "Fake" is a throwaway checkout whose server I scripted.

### Raw comparison

```text
tools/list                           bytes-same  6319
run_metric_query net_revenue/month   bytes-same  3362
describe_metric churn_rate           bytes-same   589
describe_metric without its argument bytes-same   324
unknown tool                         bytes-same   107
list_metrics without arguments       bytes-same 12658
a range with no rows (2030)          bytes-same  3504
get_experiment_results               bytes-same  1840
net_revenue by day, no order_by      same size, rows in another order (the lake's; not the copilot's doing)
initialize                           same instructions; no `prompts` and `resources`, which are empty in the platform's
```

### Failures

```text
fake exits at once           all tools: platform_unavailable "Connection closed"; the reason is on stderr; exit 0
fake dies during a call      that call and the next: platform_unavailable
fake prints garbage          ignored, the call's result still arrives
cancelled call               no late answer, the next call works
two calls at once            1 s and 2 s calls both back after 2.0 s
no git on the PATH           platform_unavailable "No such file or directory: 'git'"
no environment at all        starts; queries say lake_unavailable (DuckDB needs HOME), as in the notes
```

### Leftover processes

```text
real: stdin closed / SIGTERM / SIGKILL during a query   gone, no child left
real: stdin closed / SIGKILL during start-up            gone, no child left
fake: stdin closed during a 60 s call                   exit 0 after 2.2 s, child stopped
fake: SIGTERM or SIGKILL during a 60 s call             the child lives until its call ends
fake: hangs forever at start, stdin closed              both stay
```

The last two need a platform server that hangs, which the real one didn't do in any probe. Not a finding.

### Ctrl-C

```text
make mcp in a pseudo-terminal
Ctrl-C, 10 s, Ctrl-C, 15 s    still there
Ctrl-D                        gone, status 0
Ctrl-C then Ctrl-D            gone
```

The platform's own server ignores SIGINT in the same way: it is the SDK's thread reading stdin.

### Baseline

`agent.platform_server` of `main` and `mcp_server("platform", ...)` of this branch, printed with the recorded server name, model, effort and request limit:

```text
identical
```

### Start-up time

```text
platform 0.86 s, copilot 1.39 s until `initialize` is answered
```

## Findings

1. **must-fix**, `docs/claude-setup.md:29`: "Ctrl-C to quit" doesn't work. See "Ctrl-C". Say Ctrl-D.
2. **suggestion**, `docs/claude-setup.md:28`: when the platform's server crashes at start, the message says only "Connection closed", and `make connect` can pass, since it doesn't start that server. Point to the log.
3. **suggestion**, `packages/evals/agent.py:121`: only a tool call reveals that the platform is gone. If it crashed at start and Claude answers without calling a tool, the run is graded.
4. **suggestion**, PR description: "Part of #2" should be #3.

## Not checked

- Claude Desktop, macOS, and a real model: none here, or not allowed in this review.
- `make ask` and `make eval` themselves: I only looked at the recipes and ran the tests' stand-in for `claude`.
