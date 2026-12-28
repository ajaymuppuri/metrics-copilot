# Review: time limit for metrics-platform's server (PR 87), round 1

Reviewed head: `f9d8ad7c8539c68e5372bfa7047f8eaf212fe1ff`

## Verdict

**Changes needed, 1 must-fix.** The limits work, at startup and per call, and a call that times out breaks nothing after it. But the message for a timed-out call says the platform's server isn't available and must be restarted, while other calls to it succeed. One suggestion, for the test.

## Change map

| File | What it does now |
|---|---|
| `packages/copilot/server.py` | 20 seconds for `initialize` and for `tools/list`, 50 for each tool call. A time-out answers `platform_unavailable` |
| `packages/evals/spec.py` | `load_yaml`, the loader that refuses a repeated key, can be used by other modules |
| `packages/evals/judge.py` | Reads the judge's cases with `load_yaml` |
| `tests/test_copilot.py` | A stand-in platform server that hangs at `initialize`, `tools/list` or a tool call |
| `tests/test_judge.py` | A repeated key in a cases file is refused |
| `docs/claude-setup.md` | The `platform_unavailable` row names the time limits |

## Flow

```mermaid
flowchart TD
    S[Copilot starts] --> I["initialize, 20 s (new limit)"]
    I -->|answers| L["tools/list, 20 s (new limit)"]
    I -->|"too late (new), dies, not there"| U[Every platform tool: platform_unavailable]
    L -->|"too late (new) or dies"| U
    L -->|answers| R[Ready]
    R --> C["Tool call, 50 s (new limit)"]
    C -->|answers| A[Result]
    C -->|dies| U2[platform_unavailable, restart]
    C -->|"too late (new)"| T["Same message as a dead server (must-fix)"]
    T --> N[The next call still works]
    U2 --> E[Eval: outcome error]
    T --> E
```

## Tests

Every part of `make test` passed: 477 tests, lint, the README table check, and the reference check, whose last line is `24 passed, 0 failed, 1 rule`. No test was skipped. The parts ran at the same time, not as one `make test`.

| File | Passed | Failed | Skipped |
|---|---|---|---|
| `tests/test_copilot.py` (changed) | 7 | 0 | 0 |
| `tests/test_judge.py` (changed) | 38 | 0 | 0 |
| `tests/test_spec.py` | 45 | 0 | 0 |
| `tests/test_recording.py` | 15 | 0 | 0 |
| 12 other files in `tests/` | 250 | 0 | 0 |
| 10 files in `deployments/metrics-platform/tests/` | 122 | 0 | 0 |

## Criteria (from the PR description and the review request)

| Criterion | | Evidence |
|---|---|---|
| Every request to the platform's server has a limit | ✅ | "Real limits"; `tests/test_copilot.py::test_a_platform_server_that_hangs_is_an_error_not_a_wait` |
| The message is true and useful in each case | ❌ | True at startup and when the server dies. Not for a timed-out call: "Late and hanging calls" |
| A time-out doesn't break the next call, a late answer or a call beside it | ✅ | "Late and hanging calls" |
| Startup stays under the evals' 60 seconds | ✅ | "Real limits": 39.7 s, close to the worst case of two 20 s limits |
| An eval records a time-out as an error, not as Claude's answer | ✅ | "Eval"; `tests/test_recording.py::test_a_copilot_that_cannot_query_is_an_error_not_a_tool_error` |
| The server ends when its client goes away | ✅ | "Client goes away", with one limit that `main` has too |
| The hang tests fail without the fix | ✅ | "The hang tests" |
| `load_yaml` changes nothing for the evals; a repeated key in the cases is refused | ✅ | "Loader"; `tests/test_judge.py::test_a_case_with_a_repeated_key_is_refused` |
| Docs moved with the code | ✅ | `docs/claude-setup.md` is the only page that names the error. The must-fix adds a row |

## What I ran

A stand-in platform server behind the real `serve()`, asked over stdio.

### Late and hanging calls

Call limit set to 1 second. The late answers come after 1.5 seconds.

```text
answers late, then two more calls
  late1   1.0s  ERR  The data platform's MCP server isn't available: it didn't answer within 1 seconds. ... restart this server
  after   0.0s  ok   {"metrics": ["after"]}
  after2  0.0s  ok   {"metrics": ["after2"]}
handles one call at a time, blocked for 1.5 s
  block   1.0s  ERR  (same message)
  after   0.5s  ok
four calls at once
  fine1   0.0s  ok
  fine2   0.0s  ok
  hang    1.0s  ERR  (same message)
  late2   1.0s  ERR  (same message)
  after   0.0s  ok
dies at a call, or at startup
  every call    ERR  The data platform's MCP server isn't available: Connection closed
```

### Real limits

```text
initialize answers after 18 s, tools/list never: ready after 39.7 s, then each call: "didn't answer within 20 seconds"
a call that hangs: 50.0 s, "didn't answer within 50 seconds"; the next call: 0.0 s, ok
```

### Eval

The time-out's message as a failed tool result, given to `evals.agent._Recorder`:

```text
ClaudeError: the MCP server failed: {"error": {"code": "platform_unavailable", ...
```

`run_question` turns that into the outcome `error`.

### Client goes away

The client closes the copilot's stdin while the platform hangs. "Reads" still reads its stdin, "stuck" reads nothing.

```text
                         this PR                       main
at a call, reads         ends in 0.1 s, none left      the same
at a call, stuck         ends in 2.1 s, none left      the same
at startup, reads        ends in 18.9 s, none left     copilot still running after 62 s
at startup, stuck        ends in 21.3 s, none left     copilot still running after 62 s, platform left
```

A stuck platform process is left behind if the copilot is killed before its own 2-second wait ends: seen with SIGTERM (here and on `main`), and with the MCP Python client, which itself waits only about 2 seconds. This PR doesn't cause that.

### The hang tests

```text
main's server.py, this PR's tests                    3 failed, each at the test's own 20 s limit
stand-in starts 1 s late (slower than the 0.5 s)     3 passed: the call case then stops at initialize
forward() without read_timeout_seconds=CALL_SECONDS  3 passed: the change isn't noticed
```

### Loader

```text
load_cases(tests/judge_cases.yaml): 13 cases
25 eval files and the cases file: load_yaml gives the same as yaml.safe_load
```

## Findings

1. **[must-fix]** `packages/copilot/server.py:261`: a call that times out gets the message of a dead server: "isn't available ... restart this server". That isn't true when only this call was slow: the calls beside it and after it worked. Claude would tell a business user that the data platform is down and to restart the app, instead of trying again or asking for less. Give the time-out its own message, with the same code so that evals still record an error. I tried this in a copy: all 7 tests of the file pass once the test looks for "within 0.5 seconds".

   ```diff
   +def _too_slow(name: str) -> types.CallToolResult:
   +    """The platform's server may still be fine: other calls can work."""
   +    return _error(
   +        UNAVAILABLE,
   +        f"The data platform didn't answer {name} within {CALL_SECONDS:g} seconds. Try once more, "
   +        "with a shorter period or fewer dimensions if it was a query. If that fails too, run "
   +        f"`make connect` in {ROOT} to see what is wrong, then restart this server (in Claude "
   +        "Desktop, quit the app and open it again).",
   +    )
   ...
                    except MCPError as error:
   -                    if error.code not in (types.CONNECTION_CLOSED, types.REQUEST_TIMEOUT):
   +                    if error.code == types.REQUEST_TIMEOUT:
   +                        return _too_slow(params.name)
   +                    if error.code != types.CONNECTION_CLOSED:
                            raise
   -                    reason = _why(error, CALL_SECONDS)
   +                    reason = str(error)
   ```

   `_why` then needs no `seconds`: only startup uses it. In `docs/claude-setup.md`, take "50 for a tool" out of the "Every tool" row and add a row: "One call answers `platform_unavailable`, others work | It took longer than 50 seconds. Ask for a shorter period or fewer dimensions."

2. **[suggestion]** `tests/test_copilot.py:77`: both limits are 0.5 seconds, so the test can't tell them apart. It passes without the call's own limit (calls would then get 20 seconds and the message would say 50), and on a slow machine the call case passes without reaching a call. So 0.5 seconds doesn't make it fail on a slow CI, but it can stop testing the call. Give the limit that isn't under test 30 seconds, more than the test's own 20. In a copy, that version catches the missing call limit and passes with a stand-in that starts 1 second late.

   ```diff
   -server.START_SECONDS = server.CALL_SECONDS = 0.5
   +server.START_SECONDS, server.CALL_SECONDS = map(float, sys.argv[3:])
   ...
   -@pytest.mark.parametrize("hangs_at", ["initialize", "tools/list", "tools/call"])
   +# The limit that isn't under test is longer than the test may take.
   +@pytest.mark.parametrize(
   +    ("hangs_at", "start", "call"),
   +    [("initialize", "0.5", "30"), ("tools/list", "0.5", "30"), ("tools/call", "30", "0.5")],
   +)
   ```

   `_ask_twice` passes the two limits on, after `hangs_at`.

## Not checked

- A real query that takes longer than 50 seconds, and what the real platform server does with it afterwards.
- Claude Desktop, and Claude Code's own 60-second limits: read in `packages/evals/claude.py`, not run. `make eval`, `make ask` and `make judge-check` were not run.
