# ADR-0006: Claude is the chat UI; this repo ships an MCP server

- **Status:** Accepted; the harness's use of the Claude API replaced by [ADR-0023](0023-evals-on-the-plan.md); Claude as the only place to ask replaced by [ADR-0045](0045-own-web-page.md)
- **Date:** 2026-12-21

## Context

Users need somewhere to ask questions. metrics-platform already registers an MCP server in Claude Desktop and Claude Code.

## Decision

Users ask in Claude (claude.ai or Claude Desktop). This repo provides an MCP server, used as a connector, that builds on metrics-platform's tools and adds context and governed SQL. The rules (never invent a metric, `core_metrics` only, cite the source) are enforced in the server and stated in tool descriptions. The eval harness calls the Claude API with the same MCP tools.

## Alternatives considered

- **A custom standalone chat app.** Chosen briefly for full control over the system prompt and logging, then dropped: it is a lot of build effort that doesn't test the context engine, and users already work in Claude.

## Consequences

- We don't control the system prompt or the model in the app, so rules can't rely on prompting: they live in the server.
- Users may have other MCP servers connected, which we can't predict (podcast note 6).
- Evals approximate the app by using the same tools through the API.
