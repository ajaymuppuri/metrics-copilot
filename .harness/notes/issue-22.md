# Issue #22: Phase 1 4/9: Copilot MCP server that passes through metrics-platform's tools

## Ajay

## Round 0: implementer

- The dependency on #18 is waived: Ajay moved the full baseline later (coordinator's note). `SERVER=platform` gives Claude the platform's server exactly as before.
- The issue's "eval lake" and 4,633.89 are out of date (ADR-0017): the lake test compares everything the copilot's server gives with what the platform's own gives on the connected lake.
- When the platform's server never starts, the five tool names are listed without schemas, so that each call can say what to run. The names are the only copy, and the lake test compares them.
- `claude` sees the copilot connected even when the platform's server behind it is gone, so the eval harness treats a `platform_unavailable` answer as a failed run, not as a wrong answer.
- The copilot doesn't restart a dead platform server: restarting the client does.
- DuckDB needs `HOME` to find its extensions. Claude Desktop passes it; a client that passes no environment at all gets `lake_unavailable`, from the platform's server just the same.
- `packages/copilot/__init__.py` is empty, so that it merges cleanly with #19's.
- [for Ajay] Not tried in Claude Desktop or on macOS, and no eval run with a real model (#26, #27).

## Round 1: reviewer

- Results are the same bytes as the platform's own server gives, not only equal after parsing.
- Ctrl-C doesn't stop `make mcp`, nor the platform's own server: the SDK's thread waits on stdin. Ctrl-D does.
- A platform server that hangs inside a call outlives a killed copilot until the call ends, as it runs in its own session. The real one left nothing behind.
- [for Ajay] Still not tried in Claude Desktop or on macOS.

## Round 2: reviewer

- Ctrl-D quits `make mcp` in under a second. The merge with #19 kept both features.
