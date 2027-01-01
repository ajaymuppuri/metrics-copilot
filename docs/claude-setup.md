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
| `compare_periods` | A certified metric in two periods: the change in total, per part of each breakdown and on the largest days, and whether each later week lies outside the range of the four weeks before ([ADR-0040](decisions/0040-linking-product-to-revenue.md)). Refuses a rate, which can't be added up | the copilot |
| `run_sql` | Rows of the five `core_metrics` tables, by a checked SQL query, labelled uncertified ([ADR-0033](decisions/0033-sql-tool-rules.md)) | the copilot |
| `get_context` | What a question names: metrics, dimensions and glossary terms, with their direct neighbours ([ADR-0027](decisions/0027-what-get-context-returns.md)), and in `moved_by` the metrics that can move them ([ADR-0040](decisions/0040-linking-product-to-revenue.md)). Reads the graph only | the copilot |

## Rules

We don't control Claude's prompt in the app, so the server carries the rules ([ADR-0006](decisions/0006-interface-claude-plus-mcp.md)):

| Rule | How |
|---|---|
| Call `get_context` first | The instructions, which replace the platform's, and every tool's description |
| Never invent a metric | `run_metric_query` and `compile_metric_query` answer `unknown_metric` with the closest certified names, and don't call the platform, if any name asked for isn't certified. A `list_metrics` search with no match says the same: don't calculate it. The instructions and descriptions add: not from other metrics either. A change, difference or share of a certified metric is fine |
| Cite the source | A result of `run_metric_query`, `get_experiment_results` or `compare_periods` has `source`: `{certified, metrics, tables}`. The instructions and descriptions ask Claude to name it, and the time period. That an answer does it, or has the uncertified label, is checked in code only in Claude Code with `SETUP=checked` ([ADR-0039](decisions/0039-focused-agents-in-claude-code.md)), not in Claude Desktop |
| Say where the metric differs from the question | The same results have `definitions`: what each metric in them counts, in the platform's words. The instructions and descriptions ask Claude to give the number and say the difference, such as another date or currency ([ADR-0032](decisions/0032-definitions-with-the-numbers.md)) |
| SQL only for what no certified metric answers | `run_sql` reads one table per query, at most 200 rows (fewer if they are long) and 10 seconds, and calculates only `count(*)`, `sum`, `avg`, `min` and `max`; anything else is refused before it runs. Its results have `source` with the label `uncertified`, `data_up_to` and `column_definitions`. That MRR, churn and the like aren't worked out with a sum is asked in the instructions, not enforced |
| Say how recent the data is | The same results have `data_up_to`, the latest day of each table behind them (for an A/B test, the last day a visitor first saw a test), read again for each result, or null if it can't be read ([ADR-0030](decisions/0030-data-up-to.md)). The instructions and descriptions ask Claude to say it in every answer with a number |
| Say what a result doesn't cover | The same results have `warnings`, a list that is empty when all is well ([ADR-0036](decisions/0036-checks-on-results.md)). The codes: `starts_before_data` and `ends_after_data`, `more_days_than_asked`, `day_not_over`, `data_is_old`, `not_checked`, `nothing_found`, `cut_off`, `days_missing`, `counting_changed` and `days_not_checked` ([ADR-0043](decisions/0043-missing-days-and-changed-counts.md)), and for a comparison `periods_differ` and `few_usual_weeks`. `days_missing` also says what else came on these days ([ADR-0046](decisions/0046-look-into-missing-rows.md)). The instructions and descriptions ask Claude to say each of them |
| Hold back a number that failed a check | If the platform's latest data check failed for a table behind a number, on a day asked about, Claude gets the error `check_failed` with the check's name instead of the number, and is told to say so ([ADR-0037](decisions/0037-hold-back-on-a-failed-check.md)). Without a result to go by, the number comes with the warning `not_checked` |
| Claim a cause only as far as the data goes | The instructions give the steps for a "why" question: compare, follow `moved_by`, list the product changes, check those who didn't get the change, then say what was found, what speaks against it and what isn't known ([ADR-0040](decisions/0040-linking-product-to-revenue.md)). Not checked in code |
| Ask back only when the numbers differ | The instructions and `get_context`'s description: only when it says `ask_back: true`. The one exception is a team's name in `named_teams` that is only an ordinary word ([ADR-0029](decisions/0029-teams-in-a-question.md)) |

The certified names and the tables come from the graph, so without it the queries and results answer `graph_unavailable` instead of an answer with no source. Everything else the platform's server returns is passed on as it is.

## Claude Desktop

```bash
make mcp-config   # METRICS_PLATFORM_DIR=<path> make mcp-config for another checkout
```

prints an entry with absolute paths, the checkout's among them. Add `metrics-copilot` under `mcpServers` in `~/Library/Application Support/Claude/claude_desktop_config.json` (Settings > Developer > Edit Config), remove `metrics-platform` if it is there, then quit the app and open it again. Run `make mcp-config` again if you move either repo.

## Choosing a user

The server answers by the asker's team ([ADR-0015](decisions/0015-team-aware-definitions.md)). A stub stands in for sign-in: a deployment's [`users.yaml`](../deployments/metrics-platform/users.yaml) maps made-up users to teams, and `COPILOT_USER` picks one when the server starts.

```bash
make mcp-config USER_ID=finance-user   # adds COPILOT_USER to the entry
```

Replace the entry with the new one, then quit the app and open it again. It needs the graph (`make graph`). Without `COPILOT_USER`, or with a user the file doesn't name, there is no team and the server works as without this; an unknown user is named in its log. With a team, `get_context` answers an ambiguous term with the team's own reading and the assumption to state, if the [glossary](../deployments/metrics-platform/glossary.yaml) gives the team one: "revenue" is `net_revenue` for Finance and `gross_billed_revenue` for Sales. A question that names another team gets every reading with its teams instead, and the user's own reading in case the team's name is just an ordinary word, as in "revenue by product" ([ADR-0029](decisions/0029-teams-in-a-question.md)). After a change to the glossary, or an update of this repo, run `make graph`.

**The stub is not security:** anyone can set any user, so it must never guard data. `make ask` always asks as no user, and `make eval` as the eval's [`user`](../evals/README.md#fields) or as none, whatever `COPILOT_USER` your shell holds.

## Turning SQL off

Add `"COPILOT_SQL": "off"` to the entry's `env`, then quit the app and open it again. Claude then has certified metrics only. Without it, or with `"on"`, `run_sql` is there; any other value turns it off too.

## The query log

([ADR-0035](decisions/0035-query-log.md)) Every call of `run_sql`, `run_metric_query`, `get_experiment_results` and `compare_periods` adds one line of JSON to `data/queries.jsonl` in this repo, which git ignores. It never holds the result's rows, but the query can name an account. Follow it with:

```bash
tail -n 5 -F data/queries.jsonl
```

| Field | Meaning |
|---|---|
| `time` | When the call came in, UTC |
| `tool` | `run_sql`, `run_metric_query`, `get_experiment_results` or `compare_periods` |
| `user`, `team` | Who asked, if [chosen](#choosing-a-user) |
| `status` | `ok`; `refused`: a rule turned it down, and the query never ran; `failed`: any other error |
| `error` | The error's code |
| `arguments` | What Claude asked the tool for |
| `sql` | For `run_sql`, Claude's query. For `run_metric_query`, the SQL the platform says it ran, so null after an error. For `compare_periods`, the same for all its queries, one after the other. `get_experiment_results` doesn't give any |
| `row_count`, `truncated` | The rows Claude got, and whether there were more. For `run_sql` and `run_metric_query` |
| `warnings` | The codes of the result's [warnings](#rules) |
| `seconds` | How long the whole call took, with finding out how recent the data is |
| `engine`, `engine_version` | `duckdb` and the version that DuckDB itself gave, on the connection that was then given the query. Only for `run_sql`: the platform runs the others and doesn't say in what |

All fields are always there, null if they don't apply. The names stay as they are, since a UI will read them. The queries the server makes itself, for `data_up_to`, aren't logged. If the log can't be written, the answer still comes, and the server's own log says why. The file only grows: delete it whenever you like.

`COPILOT_QUERY_LOG=<path>` in the entry's `env` picks another file. `make eval` and `make ask` write to `data/eval-queries.jsonl`, so that their queries don't mix with yours, and the tests to a temporary folder.

## Chat in Claude Code

```bash
make chat                 # as today; Ctrl-C twice to end it
make chat SETUP=checked   # code checks each answer's label and source first (ADR-0039)
make usage                # what your questions used, per day and setup
```

`make chat` opens Claude Code on your Claude plan with the copilot's tools and nothing else: no shell, files, web or other servers. What you type yourself is up to you: a line that starts with `!` runs in your shell, and Claude sees its output. `USER_ID=<user>` asks as [that user](#choosing-a-user). With `checked` you see the first answer, then the reason it was sent back, then the new one: the last one counts. The check knows only the results of the current question: an answer that repeats an earlier SQL figure without a new query goes out without the label.

When the chat ends, it adds one line per question to `data/usage.jsonl`, which only you can read. The queries themselves are in the [query log](#the-query-log) as always.

| Field | Meaning |
|---|---|
| `time`, `day` | When you asked: UTC, and your local day |
| `setup`, `models` | How Claude was set up, and which models answered |
| `requests`, `tool_calls` | How many requests to a model and calls of the copilot's tools it took. A small request with which Claude Code names the chat counts too |
| `tokens` | `input`, `output`, `cache_read`, `cache_write` |
| `cost_usd` | What the tokens would cost on the API, by Claude Code's estimate. Not what you are charged: within the plan's limits a question costs nothing extra |
| `seconds` | From your question to the end of the last answer |
| `sent_back` | How often the check sent an answer back, null if its notes couldn't be read |
| `plan` | The use of your plan's limits, `five_hour` and `seven_day` in percent, as Claude Code last showed it. It is of your whole account, not of the question, and null when unknown |

The numbers are Claude Code's telemetry, sent to `make chat` on this machine only. The question, the answer, the tools' inputs and your account are never in the file. Claude Code itself keeps the chat's text in `~/.claude`, like any other chat. A chat that is killed (`kill -9`) isn't logged. Nor is one that you take up again with the `claude --resume` line Claude Code prints at the end, which also starts without the options of `make chat`: start a new `make chat` instead. In Claude Desktop there is only the query log: the app tells a connector no tokens or cost.

**A chat doesn't stop at your plan's limit.** With usage credits turned on in claude.ai, Claude goes on and bills them ([ADR-0023](decisions/0023-evals-on-the-plan.md)); an eval run stops. Turn them off if you never want that. The status line shows how full the limits are.

## A web page of your own

```bash
make web                       # prints an address that only this computer can open; Ctrl-C ends it
make web USER_ID=finance-user  # asks as that user
```

A page to ask the copilot, with conversations ([ADR-0045](decisions/0045-own-web-page.md)). Claude Code answers on your Claude plan, signed in by you, with the copilot's tools and the check of `SETUP=checked`. The page shows:

- the steps while Claude works, then the answer once the check has passed it, or that it didn't pass;
- from the results and not from Claude's text: **certified** or **uncertified**, the metrics and tables, how recent the data is, every warning, and a number that was held back. Of a result that was too long for Claude, only the warnings' names are known;
- each query's result with its SQL: as a chart where one fits, with the table folded below it, or else as a table. Days or months give a line, one breakdown gives bars, a comparison both periods. Point at a line, or use the left and right keys, to read its values. Ask for "a pie chart" or "bars" to get another kind, where the numbers allow it: "show that as a pie" draws the last ones again, without using the plan. An A/B test is a table, without SQL;
- the time, tokens and cost at API prices, which isn't what your plan is charged.

**A follow-up goes on with the conversation:** Claude remembers its earlier questions and answers, and they stay on the page. The page says when an answer's figures come from earlier, or may be uncertified ones from there. Each follow-up reads the whole conversation again, so for a new topic start a new one: it uses less of your plan. Stop ends Claude, and so does closing the page. A question that was stopped or failed stays on the page, but Claude doesn't remember it.

**Conversations are saved on this computer only,** one file each in `data/web-threads/` of the folder `make web` was started in, until you delete them on the page. With `USER_ID` you see that user's. You can open one again and read it as it was, with the data of that day, or ask on. Claude Code deletes its own copy after a while (30 days by default), and then you can only read it. Deleting one on the page deletes both files, but not the lines below. Removing that folder, such as a worktree, also removes its conversations.

It writes the same files as `make chat`: a line of numbers per question in `data/usage.jsonl`, with `plan` null, as Claude Code gives the limits only in a terminal, and each query in the [query log](#the-query-log). A stopped question is only in the query log: what it used isn't known. Unlike a chat, the page stops at your plan's limit, and when Claude Code would go on with paid credits. What was sent by then may be billed.

The address holds a key that is new on each start, so an old one stops working. Don't share it, and don't put the page behind a public address: Claude's terms allow your own sign-in, not answering others through your plan.

## Troubleshooting

| Symptom | Fix |
|---|---|
| Every tool answers `platform_unavailable` | The platform's server didn't start, died, or didn't answer within 20 seconds at startup. The message says why. Run `make connect`, then quit the app and open it again. |
| One call answers `platform_unavailable`, others work | It took longer than 50 seconds. Ask for a shorter period or fewer dimensions. |
| A tool answers `graph_unavailable` | Run `make graph` here. No restart is needed. |
| With `COPILOT_USER` set, the server stops at startup | No graph, or a team in `users.yaml` that the graph doesn't have. The log says which: correct the file, or run `make graph` if the graph is missing or old, then quit the app and open it again. |
| `check_failed` | A data check of the platform failed for that table. The message names it. Repair the data or the model there and build again: the next result that passes releases the number. No restart is needed. If the check was renamed or removed there, only a new lake releases it: `make lake-reset` and `make lake` in the platform's repo. The first deletes the lake. |
| `checks_unreadable` | The platform's check results couldn't be read in 3 seconds, for example while it loads data. Try again. If it stays, run `make connect`. |
| Every number has the warning `not_checked` | The lake is from before the platform kept its check results, or its last build stopped early. Build it again there (`make lake`). |
| `unknown_metric` for a metric the platform has | The graph is older than the platform: run `make graph`. |
| The server fails to start in the desktop app | Run `make mcp` in a terminal: it should wait silently for input (Ctrl-D to quit). Any error printed there is the cause, also when the message above says only "Connection closed". Check that the paths from `make mcp-config` still exist. |

Errors of the tools themselves, such as `lake_missing`, are the platform's: see its `docs/claude-setup.md`.
