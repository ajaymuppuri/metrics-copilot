# Review of #12, round 2

## Verdict

**Passed, 0 must-fix. Not an approval yet: that waits for Ajay's OK.** The three must-fixes and the `seconds` suggestion from round 1 are fixed, the new tests fail without the fixes, and I found nothing the fixes broke. One suggestion: the PR description is out of date.

Reviewed head: `4d8cfa1`.

## Change map

| File | What it does now |
|---|---|
| `packages/evals/agent.py` | Runs one question with an MCP server's tools and returns the transcript. **New in this round:** a 60 s limit on the server's start and on each call; the clock covers only the question |
| `packages/evals/transcript.py` | The record that grading reads. **New:** `total_usage`, the tokens of all requests |
| `Makefile` | `make ask Q="..."`. **New:** a `$` in the question stays as typed |
| `deployments/metrics-platform/tests/test_agent.py` | 12 tests with a scripted Anthropic API. **New:** two for a server that hangs, and the token sum |
| `tests/test_project.py` | **New:** a question with `$` reaches the command unchanged |
| `AGENTS.md` | `make ask` and its credentials, `agent.py` in the folder table (unchanged since round 1) |

## Flow

Green is new in this round.

```mermaid
flowchart TD
    Q["make ask Q=..."] --> V["Q kept as typed"]
    V --> C{"credentials?"}
    C -- no --> X["message, exit 1"]
    C -- yes --> S["start MCP server,<br/>initialize, list tools"]
    S -- "doesn't start" --> E["error"]
    S -- "no answer in 60 s" --> H["error, timed out"]
    S --> K["start the clock"]
    K --> A["model request, at most 15"]
    A -- "API fails after retries" --> E
    A -- refusal --> F["model_refusal"]
    A -- "end_turn, or cut short" --> D["completed, with stop_reason"]
    A -- tool_use --> T["call tools, record text"]
    T -- "server dies" --> E
    T -- "no answer in 60 s" --> H
    T -- "15 requests used" --> M["max_turns"]
    T -- "result or tool error" --> A
    classDef new fill:#d4f4dd,stroke:#2a7
    class V,H,K new
```

## Tests

| File | Passed | Failed | Skipped |
|---|---|---|---|
| `deployments/metrics-platform/tests/test_agent.py` | 12 | 0 | 0 |
| `deployments/metrics-platform/tests/test_lake.py` | 3 | 0 | 0 |
| `tests/test_checkout_platform.py` | 6 | 0 | 0 |
| `tests/test_platform.py` | 9 | 0 | 0 |
| `tests/test_project.py` | 3 | 0 | 0 |
| `tests/test_spec.py` | 39 | 0 | 0 |

Last line of `make test`: `72 passed in 21.89s`. CI's `test` check passed on `4d8cfa1`.

## What I ran

### Each fix taken out, in a scratch copy

| Taken out | Result |
|---|---|
| `read_timeout_seconds` | Both hang tests never end (stopped by my own 25 s limit) |
| `override Q := $(value Q)` | `test_make_ask_passes_a_dollar_sign_on_unchanged` fails: "over 00 in "Nov", and what is this?" |
| The sum (last request only) | `test_tokens_are_counted_for_each_request_and_summed` fails |
| The later clock start | `test_a_server_that_does_not_start_is_an_error` fails |

### Servers that hang or are slow

My own scripted replies and small servers, with a 3 s limit:

| Case | Outcome | `seconds` | Whole run |
|---|---|---|---|
| Call blocks the server's process, which also ignores SIGTERM | `error`, "'tools/call' timed out" | 3.0 | 7.6 s |
| One good call and one that hangs, in one reply | `error`, both calls recorded, only the second as an error | 3.0 | 4.0 s |
| Two calls that hang, in one reply | `error`, both recorded | 6.0 | 6.8 s |
| A 1 s call | `completed` | 1.1 | 2.0 s |
| Three 1.5 s calls in a row (4.5 s in total) | `completed`: the limit is per call | 4.5 | 5.6 s |
| Real server, an API that answers at once | `completed` | 0.08 | 1.3 s |

The last row recorded 1.1 to 1.3 s in round 1. No server process was left running.

### make ask

With `UV=echo`, so it prints the command. Each came out the same from the command line and from the environment:

```text
Who paid over $500 in "Nov"?
$(shell echo HACK) $$5 ${HOME} `id`
it's #1, a\b = 50%
```

Without a question: `Ask a question: make ask Q="..."`. Without credentials: ``No Anthropic credentials. Run `ant auth login` or set ANTHROPIC_API_KEY (never commit a key).``

## Acceptance criteria

| Criterion | | Evidence |
|---|---|---|
| All 5 tools reach the model | ✅ | `test_the_model_gets_the_five_tools_and_only_the_date_and_instructions` |
| `net_revenue` rows match `MetricsService` and are in the transcript | ✅ | `test_a_query_is_recorded_with_the_rows_the_service_gives` |
| A tool error goes back, is recorded, and the run continues | ✅ | `test_a_tool_error_goes_back_to_the_model_and_the_run_goes_on` |
| Each outcome | ✅ | Seven tests, and "Servers that hang or are slow" |
| Token counts summed over requests | ✅ | `test_tokens_are_counted_for_each_request_and_summed` |
| The tests pass without network access to Anthropic | ✅ | Shown in round 1 with no network at all; the new tests use the same scripted client |
| A real `make ask`, or the PR says it wasn't run | ✅ | The PR says so |

## Findings

**Round 1**

| Finding | Now |
|---|---|
| A hung MCP server hangs the run | Fixed |
| `make ask` changes a question that contains `$` | Fixed |
| The test for summed tokens is missing | Fixed |
| `seconds` includes the server's start and stop | Fixed |
| Should a reply that was cut short be `completed`? | Settled: the runner records the stop reason, and #13 (PR 64) fails any answer that didn't end with `end_turn` (`packages/evals/grade.py:88` there) |

**New**

**1. [suggestion] The PR description is out of date.** It still says "69 passed", token counts "per request", and, under "Not tested", "MCP calls have no timeout". Now it is 72 tests, the counts are also summed, and each call has a limit of 60 s.

## Not checked

- **A real request.** There are no Anthropic credentials here.
- The 60 s default itself: I only ran shorter limits.
- The SDK's own retries and `ant auth login` profiles, as in round 1.
- PR 64 beyond the line that fails a cut-off reply.
