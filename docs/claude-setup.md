# Claude setup

The copilot's MCP server, `metrics-copilot` ([`packages/copilot/server.py`](../packages/copilot/server.py)), gives Claude the data platform's tools. It runs on your machine over stdio: it starts the platform's own server with the checkout's Python and passes its instructions, tools, results and errors on unchanged.

**Register it instead of the platform's server, not beside it**: with both, Claude is offered every tool twice.

## Before you register it

```bash
make install   # here: the server runs with .venv/bin/python
make connect   # finds the metrics-platform checkout and its lake, or says what to run
```

The checkout needs its `make install` and `make lake`. It is `../metrics-platform`, or `METRICS_PLATFORM_DIR=<path>`.

## Claude Desktop

```bash
make mcp-config   # METRICS_PLATFORM_DIR=<path> make mcp-config for another checkout
```

prints an entry with absolute paths, the checkout's among them. Add `metrics-copilot` under `mcpServers` in `~/Library/Application Support/Claude/claude_desktop_config.json` (Settings > Developer > Edit Config), remove `metrics-platform` if it is there, then quit the app and open it again. Run `make mcp-config` again if you move either repo.

## Troubleshooting

| Symptom | Fix |
|---|---|
| Every tool answers `platform_unavailable` | The platform's server didn't start, or died. The message says why. Run `make connect`, then quit the app and open it again. |
| The server fails to start in the desktop app | Run `make mcp` in a terminal: it should wait silently for input (Ctrl-D to quit). Any error printed there is the cause, also when the message above says only "Connection closed". Check that the paths from `make mcp-config` still exist. |

Errors of the tools themselves, such as `lake_missing`, are the platform's: see its `docs/claude-setup.md`.
