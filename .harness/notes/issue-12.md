# Issue #12: Agent runner: Claude with the MCP server's tools

## Ajay

## Round 0: implementer

- The loop is the SDK's tool runner with `async_mcp_tool`, so there is no bridge or loop of our own.
- The runner turns any exception from a tool call into a tool error for the model. A dead server would then look like a tool error, so `_Session` remembers the failed call and the run ends as `error`.
- Assumption: the runner is given `thread=False`, so every request carries the whole conversation and nothing is kept on the server.
- Assumption: `max_tokens` is 16,000, a round number under the SDK's limit of about 21,000 without streaming.
- Assumption: a reply cut short (`max_tokens`, `model_context_window_exceeded`) is `completed`, with its `stop_reason` recorded: it isn't an API or MCP failure.
- Assumption: the server's environment is `Platform.env()` without the `ANTHROPIC_*` variables.
- The tests are in `deployments/metrics-platform/tests/`, because they name metrics-platform's tools and metrics.
- [for Ajay] No real `make ask` was run: there are no Anthropic credentials here.
- [for Ajay] No server-side refusal `fallbacks`: a fallback would answer with another model, and the issue counts a refusal as a failed answer.
- [for Ajay] No prompt caching is turned on, so the cache token counts will be 0 in real runs. If the eval cost matters, or the Claude app's cost should be mirrored, that is a change to ask for.

## Round 1: reviewer

- Right in every case I ran: a server that dies during, between or after calls, an API failure, the 15-request limit with a call pending, a refusal, and the exact text of 7 odd tool calls.
- A server that hangs gives no outcome at all: the run waits forever.
- `make` expands `$` in `Q`, so "over $500" reaches Claude as "over 00".
- Not checked: a real request (no credentials here), the SDK's retries, `ant auth login` profiles.
- [for Ajay] A reply cut off at the token limit counts as `completed`, and grading in #13 doesn't look at the stop reason, so a cut-off answer could pass. I'd have #13 fail it. Asked as a design question on the PR.
- Proposed rule (repo): every call to another process or service has a time limit, and a test that it ends when the other side hangs.

## Round 1: implementer

- Fixed the three must-fixes and took the `seconds` suggestion. A run whose server fails before the first request now records 0 seconds.
- Assumption: the MCP time limit is 60 s, for the server's start and for each call. A real call takes seconds at most.
- The design question: the runner stays as it is (`completed`, with the stop reason recorded), and PR 64 makes grading fail a cut-off reply.
- The token total is `Transcript.total_usage`, a property, so the stored fields don't change.

## Round 2: reviewer

- All round 1 findings are fixed or settled. Each new test fails or never ends when its fix is taken out.
- A server that blocks its process and ignores SIGTERM also ends as `error`, about 5 s after the limit.
- Not checked: a real request (no credentials here), the 60 s default itself.
- [for Ajay] The cut-off reply is failed by PR 64, not here, so merge PR 64 before any eval run counts.
- [for Ajay] The PR description still says that MCP calls have no timeout. They have one now.

## Round 3: implementer (Ajay's request)
- Ajay asked for more observability, to evaluate the tools: the text Claude writes between tool calls, and the time of each request and each call. `requests` now holds a `ModelRequest` (text, tokens, seconds) and a `ToolCall` says which request asked for it and how long it took. Grading (#13) reads none of these fields.
- Not recorded: Claude's thinking.

## Round 3: reviewer

- Times, text and request numbers were right in every case I ran, including unknown tools, invalid input, a hang and a dead server. Merged with PR 64, all 140 tests pass.
- The matching of times to calls relies on the SDK running a reply's calls in order. If the SDK starts running them in parallel, it needs another look.
- Not checked: a real request (no credentials here).
- [for Ajay] A request's time includes the SDK's waits and retries when the API is busy, so one slow request in an eval run may be the API, not Claude or our context.
