# Issue #49: Who is asking: map a user to a team (Phase 1 teams 2/5)

## Ajay

## Round 0: implementer

- Checked with Claude Code 2.1.358: an MCP server inherits the shell's `COPILOT_USER`, and the config entry overrides it, also with `""`. So `make ask` and `make eval` set it to `""`, and always ask as no user. #51 passes a user as `command(..., user=...)`.
- Assumed: `users.yaml` and the graph are read only with `COPILOT_USER` set, so without it a bad team in the file doesn't stop the server.
- Assumed: with `COPILOT_USER` set, any entry with an unknown team stops the server, not only the asker's.
- The server logs a known user's team to stderr. Nothing else uses the profile until #50.

## Round 1: reviewer

- Passed, 0 must-fix, one suggestion. Without `COPILOT_USER` the server's answers over stdio are byte for byte those of #82.
- Not checked: that Claude Code puts the entry's empty `COPILOT_USER` over the shell's, because a real run uses Ajay's plan.
- [for Ajay] With a user chosen, one wrong team anywhere in `users.yaml` stops the server for every user, as the issue asks. Fine for a stub; worth another look when real sign-in comes.

## Round 2: implementer

- Took the round 1 suggestion: the unknown-team message and the troubleshooting row now also say to correct `users.yaml`.
- Memory: not searched again for a one-message change.

## Round 2: reviewer

- Passed, 0 must-fix, no findings. Tried with a misspelt team on the real server: it stops and names the file to correct.
