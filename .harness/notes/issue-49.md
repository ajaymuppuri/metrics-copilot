# Issue #49: Who is asking: map a user to a team (Phase 1 teams 2/5)

## Ajay

## Round 0: implementer

- Checked with Claude Code 2.1.358: an MCP server inherits the shell's `COPILOT_USER`, and the config entry overrides it, also with `""`. So `make ask` and `make eval` set it to `""`, and always ask as no user. #51 passes a user as `command(..., user=...)`.
- Assumed: `users.yaml` and the graph are read only with `COPILOT_USER` set, so without it a bad team in the file doesn't stop the server.
- Assumed: with `COPILOT_USER` set, any entry with an unknown team stops the server, not only the asker's.
- The server logs a known user's team to stderr. Nothing else uses the profile until #50.
