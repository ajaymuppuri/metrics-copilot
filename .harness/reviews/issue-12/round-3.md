# Review of #12, round 3

## Verdict

**Passed, 0 must-fix. Not an approval yet: that waits for Ajay's OK.** Each step's text, tokens and time are recorded correctly, and no call got another call's time in any case I ran. Two suggestions: one test, and one line about what a request's time covers.

Reviewed head: `29d234b`. This round covers only what changed since round 2 passed: `eb40f99` and `29d234b`.

## Change map

| File | What changed in this round |
|---|---|
| `packages/evals/agent.py` | Times each model request and each tool call, records Claude's text per request, and prints the steps. Comments say where the limits of 15 requests and 16,000 tokens come from |
| `packages/evals/transcript.py` | New `ModelRequest` (text, tokens, seconds). `ToolCall` gains `request` and `seconds`. `total_usage` sums from the new place |
| `deployments/metrics-platform/tests/test_agent.py` | One new test for the steps; the token test follows the new shape |
| `AGENTS.md` | `make ask` prints each step, with time and tokens |

## Flow

Green is new in this round.

```mermaid
flowchart TD
    A["model request"] --> R["record text, tokens, seconds"]
    A -- "API fails" --> E["error: this request gets no step"]
    R -- "no tool use" --> D["done"]
    R -- "tool_use" --> C{"known tool?"}
    C -- no --> U["answered by the SDK, 0 seconds"]
    C -- yes --> S["call the server, one at a time"]
    S -- "result, tool error, hang or dead server" --> T["note the call's seconds"]
    U --> L["record each call: request number, seconds"]
    T --> L
    L -- "server failed" --> E2["error, all calls kept"]
    L -- "restart the request clock" --> A
    D --> P["make ask prints the steps"]
    classDef new fill:#d4f4dd,stroke:#2a7
    class R,T,L,P new
```

## Tests

| File | Passed | Failed | Skipped |
|---|---|---|---|
| `deployments/metrics-platform/tests/test_agent.py` | 13 | 0 | 0 |
| `deployments/metrics-platform/tests/test_lake.py` | 3 | 0 | 0 |
| `tests/test_checkout_platform.py` | 6 | 0 | 0 |
| `tests/test_platform.py` | 9 | 0 | 0 |
| `tests/test_project.py` | 3 | 0 | 0 |
| `tests/test_spec.py` | 39 | 0 | 0 |

Last line of `make test`: `73 passed, 1 warning in 23.42s`. The warning is the SDK's, about the unknown tool the test asks for. CI's `test` check passed on `29d234b`.

**Merged with PR 64** (`5e7c224`) in a temporary copy: no conflicts, and `make test` gives `140 passed, 1 warning in 30.56s`.

## What I ran

### Times and text, with calls of known length

My own server, whose tools sleep for a given time, and scripted replies that arrive after a given delay.

| Case | Recorded |
|---|---|
| One reply with: 0.3 s call, unknown tool, invalid input, 0.6 s call, another tool for 0.1 s | 0.35, 0, 0.00, 0.60, 0.10 s, in that order, all on request 0 |
| Replies delayed by 0.5, 0.3 and 0.2 s | 0.57, 0.30, 0.20 s |
| Unknown tool first and last, a 0.3 s call between | 0, 0.30, 0 s; the next request's 0.1 s call gets 0.10 |
| Good call, a call that hangs (2 s limit), good call | 0.20, 2.00 (error), 0.30 s; outcome `error` |
| Good call, a call that kills the server, one more | 0.20, 0.00, 0.00 s; outcome `error`; all three kept |
| 15 requests with one call each | 15 steps, calls on requests 0 to 14; `max_turns` |
| Cut off at the token limit; refusal | One step with its text, no calls |
| The API fails on the second request after 1 s | First step kept; the failed second is not a step (finding 2) |

In every case but the last, the steps add up to the run's total to within 0.01 s. `total_usage` was the sum of the requests each time. Text in several blocks, line breaks and non-English letters came through complete.

The time matching relies on the SDK running a reply's calls one after another, and skipping the server only for a name it doesn't know. Its code does both.

### Each new part taken out, in the temporary copy

| Taken out or broken | Result |
|---|---|
| The name check when matching times | New test fails |
| Restart of the request clock | New test fails |
| The right request number | New test fails |
| The request's text | New test fails |
| The call's seconds | New test fails |
| The text in the printed steps | New test fails |
| The time of a call that failed | **All 13 still pass** (finding 1) |

## Acceptance criteria

| Criterion | | Evidence |
|---|---|---|
| All 5 tools reach the model | ✅ | `test_the_model_gets_the_five_tools_and_only_the_date_and_instructions` |
| `net_revenue` rows match `MetricsService` | ✅ | `test_a_query_is_recorded_with_the_rows_the_service_gives` |
| A tool error goes back and the run continues | ✅ | `test_a_tool_error_goes_back_to_the_model_and_the_run_goes_on` |
| Each outcome | ✅ | "Times and text", and the outcome tests |
| Token counts summed over requests | ✅ | `test_tokens_are_counted_for_each_request_and_summed` |
| No network access to Anthropic in tests | ✅ | Unchanged: the scripted client |
| A real `make ask`, or the PR says it wasn't run | ✅ | The PR says so |
| Ajay's request: text, tokens and time per request; request and time per call; printed | ✅ | `test_each_step_is_recorded_with_its_text_and_time`, and "Times and text" |

## Findings

**1. [suggestion] No test covers the time of a failed call** (`deployments/metrics-platform/tests/test_agent.py:322`). The code is right: a call that hangs records the full limit. But when I recorded times only for calls that succeed, all 13 tests still passed. Then a hang would show 0 s, and a later call to the same tool could pass its time to the failed one. Fix: in the hang test, also assert that the call's `seconds` is at least 5.

**2. [suggestion] A request's time includes the SDK's retries, and a failed request has no step** (`packages/evals/transcript.py:43`). An API that answered at once after one "overloaded" reply was recorded as 0.6 s, which reads as a slow model. When a request fails for good, its time is only in the run's total. Neither is wrong, but someone comparing times should know. Fix: a comment on the field, such as "with the SDK's retries; a request that failed isn't recorded".

## Not checked

- **A real request.** There are no Anthropic credentials here.
- Real model latency, so whether the times are useful for comparing tools is still to be seen in the first baseline run.
