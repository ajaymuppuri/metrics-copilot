# Review of #12, round 1

## Verdict

**Changes needed: 3 must-fix, all small.** The request, the tools, the outcomes and the recorded text are right in every case I ran but one: an MCP server that hangs stops the run for good, with no outcome. Two smaller ones: `make ask` changes a question that contains `$`, and a test the issue asks for is missing.

Reviewed head: `6f3a81d`.

## Change map

| File | What it does now |
|---|---|
| `packages/evals/agent.py` | Starts an MCP server, runs one question through the SDK's tool runner (at most 15 requests), returns the transcript; prints it for `make ask` |
| `packages/evals/transcript.py` | The record that grading reads: outcome, final text, tool calls, tokens per request, seconds. Shared with #13 |
| `deployments/metrics-platform/tests/test_agent.py` | 10 tests: a scripted Anthropic API with the real MCP server |
| `Makefile` | `make ask Q="..."` |
| `AGENTS.md` | `make ask` and its credentials, `agent.py` in the folder table |

## Flow

Everything here is new.

```mermaid
flowchart TD
    Q["make ask Q=..."] --> C{"credentials?"}
    C -- no --> X["message, exit 1"]
    C -- yes --> R["run_question"]
    R --> S["start MCP server,<br/>initialize, list tools"]
    S -- "doesn't start" --> E["error"]
    S -- "never answers" --> H["must-fix: waits forever"]
    S --> A["model request, at most 15"]
    A -- "API fails after retries" --> E
    A -- refusal --> F["model_refusal, no tool run"]
    A -- "end_turn, or cut short" --> D["completed"]
    A -- tool_use --> T["call tools, record text"]
    T -- "server dies" --> E
    T -- "call hangs" --> H
    T -- "15 requests used" --> M["max_turns"]
    T -- "result or tool error" --> A
```

## Tests

| File | Passed | Failed | Skipped |
|---|---|---|---|
| `deployments/metrics-platform/tests/test_agent.py` | 10 | 0 | 0 |
| `deployments/metrics-platform/tests/test_lake.py` | 3 | 0 | 0 |
| `tests/test_checkout_platform.py` | 6 | 0 | 0 |
| `tests/test_platform.py` | 9 | 0 | 0 |
| `tests/test_project.py` | 2 | 0 | 0 |
| `tests/test_spec.py` | 39 | 0 | 0 |

Last line of `make test`: `69 passed in 15.79s`. CI's `test` check passed on `6f3a81d`.

**No test can reach the real API:** `test_agent.py` also passes (10 of 10) in a network namespace with no network. Its client has a mock transport, a fake key and the address `anthropic.invalid`.

## What I ran

My own scripted replies through `run_question`, with the real MCP server or a small one that misbehaves.

### The request

```text
POST /v1/messages   anthropic-version: 2026-10-21, no beta header
model claude-sonnet-5-6, max_tokens 16000, output_config {"effort": "medium"}, system, messages, tools (5)
system: "Today is 2026-12-24.\n\nAnswers questions about business metrics from the local metrics platform, ..."
```

Checked against the installed SDK (2.24.0): the model ID and effort value are in its types, 16,000 tokens is under its limit for a request without streaming, and `thread=False` sends the whole conversation each time. Leaving `thinking` out is right: this model always thinks.

### Outcomes

| Case | Outcome | Right? |
|---|---|---|
| Server dies during a call, or between two calls | `error`, "Connection closed" | yes |
| Server dies after its last call, then Claude answers | `completed` | yes |
| Server command doesn't exist | `error` | yes |
| API answers 529 on the second request | `error`, first call kept | yes |
| 15th reply asks for a tool | `max_turns`, 15 requests, 15 calls recorded | yes |
| `refusal` with a tool call in it | `model_refusal`, tool not run | yes |
| `max_tokens` or `model_context_window_exceeded` in mid-sentence | `completed`, text "Net revenue was 1,2" | design question |
| A call hangs | none: stopped by my own 20 s limit | **no** |
| Server never answers `initialize` | none: stopped by my own 20 s limit | **no** |

### A hang, with the fix tried

With `read_timeout_seconds=3` given to `ClientSession`, both hangs end by themselves:

```text
hang in a call:  outcome=error  err="RequestTimeoutError: Request 'tools/call' timed out"   5.7 s
no initialize:   outcome=error  err="RequestTimeoutError: Request 'initialize' timed out"   5.0 s
```

### Tool calls and their text

Seven calls in one reply: missing argument, unknown argument, bad date, unknown tool, unknown experiment, broken filter, empty result. All 7 were recorded in order with their input, 5 as errors, and each recorded text equals the text sent to the model.

### Dollar signs

```text
Q='Who paid over $500 in "Nov"?'   ->  Who paid over 00 in "Nov"?
Q='What is $(shell echo HACK)?'    ->  What is HACK?
```

With `override Q := $(value Q)` before `export Q`, both arrive unchanged, from the command line and from the environment.

### make ask without credentials

```text
No Anthropic credentials. Run `ant auth login` or set ANTHROPIC_API_KEY (never commit a key).
```

## Acceptance criteria

| Criterion | | Evidence |
|---|---|---|
| All 5 tools reach the model | ✅ | `test_the_model_gets_the_five_tools_and_only_the_date_and_instructions` |
| `net_revenue` rows match `MetricsService` and are in the transcript | ✅ | `test_a_query_is_recorded_with_the_rows_the_service_gives` |
| A tool error goes back, is recorded, and the run continues | ✅ | `test_a_tool_error_goes_back_to_the_model_and_the_run_goes_on` |
| Each outcome | ✅ | Five tests, and "Outcomes" in the report; a hang has none (must-fix 1) |
| Token counts summed over requests | ❌ | Recorded per request, summed nowhere (must-fix 3) |
| The tests pass without network access to Anthropic | ✅ | Passed with no network at all |
| A real `make ask`, or the PR says it wasn't run | ✅ | The PR says so |

## Findings

**1. [must-fix] A hung MCP server hangs the run for good** (`packages/evals/agent.py:54`)

`ClientSession` has no read timeout, so a call that never returns, or a server that never answers `initialize`, waits forever. The run gets no outcome, and one such eval would block the whole run in #15. The issue wants an MCP failure to end as `error`.

Fix: `ClientSession(*streams, read_timeout_seconds=<limit>)`. I tried it with 3 seconds: both cases end as `error` with "Request ... timed out". Please add a test with a tool that hangs and a short limit.

**2. [must-fix] `make ask` changes a question that contains `$`** (`Makefile:17`)

Make expands `Q` before exporting it: `Q='Who paid over $500?'` reaches Claude as "Who paid over 00?", and `$(shell ...)` in a question is executed. A revenue question with an amount is likely, and nothing shows that the paid answer was to another question.

Fix: `override Q := $(value Q)` before `export Q`. I tried it: both arrive unchanged, from the command line and from the environment.

**3. [must-fix] The test for summed tokens is missing** (`deployments/metrics-platform/tests/test_agent.py:155`)

The issue lists "token counts summed over requests" among the tests. The counts are recorded and tested per request, but nothing adds them up, and the notes don't say this was left out.

Fix: a total on `Transcript` (input 300, output 70, cache read 30, cache write 40 in this test), which #15 needs anyway. `transcript.py` is shared with #13, so agree there which PR adds it. If the sum should wait for #15, say so in the PR instead.

**4. [suggestion] `seconds` includes starting and stopping the server** (`packages/evals/agent.py:52`)

With an API that answers at once, a run without tool calls records about 1.1 to 1.3 s: the server's start and stop. In Claude the server is already running, so the latency in the report is too high by that much. Start the clock after `list_tools()` and stop it when the loop ends.

**5. [design-question] Should a reply that was cut short be `completed`?** (`packages/evals/agent.py:152`)

A reply that hits `max_tokens` in mid-sentence ("Net revenue was 1,2") is `completed`, with the reason only in `stop_reason`. Grading in #13 looks at the outcome and never at `stop_reason`, so a cut-off answer after the right query could pass correctness.

Options: (a) keep it, and let #13 fail any `completed` run whose `stop_reason` isn't `end_turn`; (b) count it as a failed answer here. The issue has no outcome for it, so (b) needs a new one. I'd pick (a).

## Not checked

- **A real request.** There are no Anthropic credentials here. The request was only compared with the SDK's types and source.
- The SDK's own retries: the tests turn them off, and I didn't run them.
- `ant auth login` profiles: not tried.
