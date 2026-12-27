# ADR-0023: The evals run Claude Code on the user's plan, not the API

- **Status:** Accepted
- **Date:** 2026-12-27
- **Supersedes:** the part of [ADR-0006](0006-interface-claude-plus-mcp.md) that says the eval harness calls the Claude API

## Context

The harness called the Claude API for the graded answer, the reading of it and the judge, which needs an API key and credits bought apart from a Claude plan. Before the first scored run, Ajay said he didn't want to do this through an API.

## Decision

Every model call of the harness is `claude -p`, Claude Code in print mode, signed in with the user's Claude plan. There is one way, not two behind an option. The questions, the grading rules, the prompts, the models and the efforts stay as they were.

- **The plan, never a key.** `ANTHROPIC_*`, `CLAUDE*` and `MCP_*` settings of the user's shell aren't passed on (only `CLAUDE_CONFIG_DIR`, where the sign-in is). The only sign-in taken is `/login` with a Claude account (`claude.ai`): a token's `oauth_token` is also what an `ant auth login` profile, which is billed to an API organization, reports, so it is refused. `ANTHROPIC_CONFIG_DIR` points to a folder that can't exist, so an expired login can't fall back to such a profile. A call that would use a key stops before its first request. `--bare` isn't used: it ignores the plan's sign-in.
- **Nothing of the machine in the graded run.** An empty folder, no settings files, CLAUDE.md, memory, skills, built-in tools, connectors or other MCP servers. The platform's MCP server is loaded up front, not behind tool search. A call whose server isn't connected, or which offers other tools, is an error.
- **A usage limit stops the eval run**, which keeps what it has and says so. Going on on usage credits counts as the limit: the call is stopped when Claude Code says it is using them. What it has sent by then may be billed, so only turning usage credits off in claude.ai rules a charge out.
- **Cost** is the API-equivalent figure Claude Code reports. The price table is gone.

The code is `packages/evals/claude.py`.

## Alternatives considered

- **The API with credits.** The smallest harness, with full control over the request: the system prompt is only ours, and limits and prices are explicit. Rejected by Ajay: he doesn't want a second bill or a key to manage.
- **A subagent per question in a Claude chat.** Uses the plan too and needs no local setup, but a run would be driven by hand or by a model, the subagent would see the chat's instructions and tools, and nothing could be recorded as exactly as the event stream does, so two runs couldn't be compared.
- **The Agent SDK.** The same engine and the same sign-in, with a typed Python interface, at the cost of one more dependency that bundles its own copy of Claude Code. The command the user already has is enough.

## Consequences

- Claude Code adds to the request what the API call didn't: a line saying it is an agent built on the Agent SDK, today's date, and the account's email address. No documented setting removes the email, so the harness replaces the address with `<account>` in `results.json` and `report.md`, which may be committed; the transcripts in `data/` keep it. A name an answer derives from the address isn't caught.
- Claude Code gets an update now and then, and with it what it sends can change. A comparison of runs made with different versions compares that too.
- Some settings used here (`CLAUDE_CODE_DISABLE_ENVIRONMENT_INFO` among them) aren't in Claude Code's documentation and may stop working.
- A tool result longer than Claude Code's limit (50,000 characters) reaches the model only as a preview. It is recorded as a tool error.
- An eval run competes with the user's own use of the plan. It runs 2 evals at a time.
- `make test` needs no sign-in: the tests put a stand-in for `claude` on the PATH.
