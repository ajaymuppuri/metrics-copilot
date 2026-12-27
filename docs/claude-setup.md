# Claude setup

The copilot's MCP server, `metrics-copilot` ([`packages/copilot/server.py`](../packages/copilot/server.py)), gives Claude the data platform's tools and `get_context` ([tools](#tools)). It runs on your machine over stdio: it starts the platform's own server with the checkout's Python and passes its tools on, with the [copilot's rules](#rules).

**Register it instead of the platform's server, not beside it**: with both, Claude is offered every tool twice.

## Before you register it

```bash
make install   # here: the server runs with .venv/bin/python
make connect   # finds the metrics-platform checkout and its lake, or says what to run
make graph     # builds the knowledge graph the server reads; again when the platform or glossary changes
```

The checkout needs its `make install` and `make lake`. It is `../metrics-platform`, or `METRICS_PLATFORM_DIR=<path>`.

## Tools

| Tool | What it does | From |
|---|---|---|
| `list_metrics` | Lists or searches the certified metrics | the platform |
| `describe_metric` | A metric's definition, dimensions and lineage | the platform |
| `compile_metric_query` | The SQL of a metric query, without running it | the platform |
| `run_metric_query` | Runs a metric query | the platform |
| `get_experiment_results` | Results of an A/B test | the platform |
| `get_context` | What a question names: metrics, dimensions and glossary terms, with their direct neighbours ([ADR-0027](decisions/0027-what-get-context-returns.md)). Reads the graph only | the copilot |

## Rules

We don't control Claude's prompt in the app, so the server carries the rules ([ADR-0006](decisions/0006-interface-claude-plus-mcp.md)):

| Rule | How |
|---|---|
| Call `get_context` first | The instructions, which replace the platform's, and every tool's description |
| Never invent a metric | `run_metric_query` and `compile_metric_query` answer `unknown_metric` with the closest certified names, and don't call the platform, if any name asked for isn't certified. A `list_metrics` search with no match says the same: don't calculate it. The instructions and descriptions add: not from other metrics either. A change, difference or share of a certified metric is fine |
| Cite the source | A result of `run_metric_query` or `get_experiment_results` has `source`: `{certified, metrics, tables}`. The instructions and descriptions ask Claude to name it, and the time period |
| Ask back only when the numbers differ | The instructions and `get_context`'s description: only when it says `ask_back: true` |

The certified names and the tables come from the graph, so without it the queries and results answer `graph_unavailable` instead of an answer with no source. Everything else the platform's server returns is passed on as it is.

## Claude Desktop

```bash
make mcp-config   # METRICS_PLATFORM_DIR=<path> make mcp-config for another checkout
```

prints an entry with absolute paths, the checkout's among them. Add `metrics-copilot` under `mcpServers` in `~/Library/Application Support/Claude/claude_desktop_config.json` (Settings > Developer > Edit Config), remove `metrics-platform` if it is there, then quit the app and open it again. Run `make mcp-config` again if you move either repo.

## Troubleshooting

| Symptom | Fix |
|---|---|
| Every tool answers `platform_unavailable` | The platform's server didn't start, or died. The message says why. Run `make connect`, then quit the app and open it again. |
| A tool answers `graph_unavailable` | Run `make graph` here. No restart is needed. |
| `unknown_metric` for a metric the platform has | The graph is older than the platform: run `make graph`. |
| The server fails to start in the desktop app | Run `make mcp` in a terminal: it should wait silently for input (Ctrl-D to quit). Any error printed there is the cause, also when the message above says only "Connection closed". Check that the paths from `make mcp-config` still exist. |

Errors of the tools themselves, such as `lake_missing`, are the platform's: see its `docs/claude-setup.md`.
