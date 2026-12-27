# evals-on-plan: run the evals through Claude Code on the user's plan, not the API

## Ajay

## Round 0: implementer

How it was checked: Claude Code 2.1.358 was run against a stand-in for the API on localhost (a fake
key or token, an empty `HOME`, `env -i`; no real model and no credentials), with the platform's own
MCP server on the built lake. `make test` uses `tests/fake_claude.py`, whose events copy those.

Seen that way: the server's instructions are added by Claude Code (so the system prompt is only the
date); `--setting-sources ""` with the settings in `claude.py` keeps out CLAUDE.md, memory, hooks,
skills and user MCP servers; without `CLAUDE_CODE_DISABLE_ARTIFACT` and friends nothing else showed
up either; a failed MCP server does not stop `claude -p` by itself (hence the check of `init`);
`assistant` events carry only a first count of output tokens (hence `--include-partial-messages`);
a result over 50,000 characters is replaced by a preview.

Not verified without a real run on a Mac with a plan sign-in:

- `claude auth status` reports `authMethod: claude.ai` for a `/login` sign-in (documented, not seen),
  and what a Console sign-in without a key reports.
- `apiKeySource` is `none` with a `/login` sign-in (seen with a token).
- The sign-in still works with the dropped variables and `--setting-sources ""`.
- The real API's `message_delta` usage holds the output tokens (the stand-in's did).
- A usage limit looks as the stand-in's 429 made it: a `rate_limit_event` with `rejected`, then an
  error result "You've hit your ... limit".
- `--json-schema` with the real models gives `structured_output` for both schemas.
- Subscription plans serve `claude-opus-5-6` and `claude-sonnet-5-6` at effort medium.

Choices where the brief was silent:

- Concurrency 2. One call may take 600 s before it is stopped.
- The runs in flight when the limit is hit are recorded as errors; those not started are left out,
  and `results.json` has `stopped`.
- A dead or hanging server ends the run as `error`, as before; 60 s per call, as before.
- `mcp` stays as a dev dependency: the tests' stand-in calls the real server with it.

[for Ajay] With a `/login` sign-in Claude Code tells the model your account's email address, in the
graded answer and the judge. No documented setting removes it. With `claude setup-token` and
`CLAUDE_CODE_OAUTH_TOKEN` it is not sent (the harness then uses an empty config folder). A
transcript or a committed `results.json` could quote it if an answer did.

[for Ajay] Claude Code also adds "You are a Claude agent, built on Anthropic's Claude Agent SDK."
and today's date. The claude.ai app's prompt differs anyway (ADR-0006).

Proposed rule (harness): for work on a `claude -p` wrapper, check the flags against a localhost
stand-in for the API, not only the docs: three behaviours here were not in them.

## Round 1: reviewer

- An `ant auth login` profile reports `authMethod: oauth_token` and `apiKeySource: none`, the same as a plan's token, so neither check could tell it from a plan. Seen with a fake profile against a localhost stand-in.
- `claude auth status` for a `/login` sign-in does report `claude.ai`, and gives the address as `email` (seen with a fake sign-in on Linux).
- Not checked: a real run, a Mac, and the real event when usage credits take over.

[for Ajay] If usage credits are turned on in your claude.ai settings, Claude goes on after the plan's limit and bills them. Turn them off before the first run if you never want that.

Proposed rule (harness): when a change must not cost money, test each sign-in and each used-up state that could be billed, not only a key in the environment.

## Round 1: implementer

- All 3 must-fix and both suggestions done. `/login` is the only sign-in, so round 0's note on `claude setup-token` no longer holds.
- For a reply cut off at the token limit and then a failed request, only the error text is kept (in the transcript); the outcome stays `completed`. Telling that failure from Claude Code giving up on the token limit itself needs the real shapes, which aren't known.
- Not verified: the real `isUsingOverage` event (not documented; the name is the reviewer's, from the program), and that a `/login` sign-in works with `ANTHROPIC_CONFIG_DIR` pointed at `/dev/null/no-profiles`.

[for Ajay] Your account's email is still told to the model; it is replaced by `<account>` in the two files that may be committed.

## Round 2: reviewer

- All 3 must-fix closed, no new findings. A fake `/login` works with `ANTHROPIC_CONFIG_DIR` at `/dev/null/no-profiles`, and an ant profile is out of reach with it (Claude Code 2.1.358, Linux, localhost stand-in).
- Still not checked: a real run on a Mac, and the real event when usage credits take over.

[for Ajay] Turning usage credits off in claude.ai is still the only sure way to rule out a charge: the harness stops at the first sign of them, but that request may be billed.
