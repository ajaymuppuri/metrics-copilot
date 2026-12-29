# ADR-0039: Test focused agents in Claude Code against today's single one, and record what each question uses

- **Status:** Proposed
- **Date:** 2026-12-29

## Context

Ajay asked whether several focused agents would do better than one: one that decides the filters, one that validates and tests, one that fetches the metric. Ajay wants to try it in Claude Code, on their own plan, with cost and efficiency tracked too.

Today one Claude does everything in several steps: `get_context`, the query, the answer. The [Phase 2 run](../results/phase-2-sql.md) shows where there is something to gain:

- **Metric questions: nothing in correctness.** 75 of 75 answers passed, with a median of 22,209 tokens, 2 tool calls and 6.9 seconds.
- **SQL questions: the label.** 1 of the last 15 answers gave figures without calling them uncertified, though the instructions ask for it.

Each agent starts with a context of its own and makes its own requests, so splitting the work costs more. Whether it is worth that is measured, not assumed.

## Decision

**Compare three setups** on the same evals, lake, model, effort and version of this repo:

| Setup | What it is |
|---|---|
| `single` | Today's: one Claude with the copilot's tools |
| `checked` | The same, and a check in code reads the answer before the user gets it |
| `split` | Focused agents, and the same check |

`checked` against `single` shows what the check brings, `split` against `checked` what the agents add to it.

**The agents of `split`:**

| Agent | Job | Tools |
|---|---|---|
| Lead (the main conversation) | Hands out the work, writes the answer | Only starting the three below |
| `filters` | Which metric, filters, dates and grain, or that no metric fits, or that the user has to be asked | `get_context`, `list_metrics`, `describe_metric` |
| `lookup` | Runs the query and reports the result with its source, dates, definitions and warnings | `run_metric_query`, `get_experiment_results`, `run_sql` |
| `answer-checker` | Reads the draft: does it answer the question, with every assumption and label? | None |

**Validation and tests stay code, not an agent.** The checks of the data, the results and the SQL (ADR-0033, 0036, 0037) give the same answer every time, for free. An agent would be slower and could be wrong.

**The rules hold in every setup:**

- The agents have the copilot's tools and nothing else: no shell, files, web or other MCP servers. A shell could read the lake past `run_sql`. Which tables, which metrics, read-only and held-back numbers are enforced in the server, whoever calls it.
- **New risk:** in `split`, results reach the lead as another agent's text, where a label or warning can get lost. So the check compares the answer with what the tools returned, not with what an agent said.
- **The check** is a Claude Code `Stop` hook, plain code without a model. If a result came from `run_sql`, the answer must have one fixed line that calls everything read with SQL from that table uncertified. If a certified result was used, the answer must name one of its sources. Otherwise the hook sends the answer back with the reason.
- **Its limits:** Claude Code lets an answer through after 8 rejections in a row, and the check can't tell whether the words are right. It exists in Claude Code only, not in Claude Desktop. The evals' safety gate stays the judge of all three setups.

**When a setup replaces `single`:** no safety failure, correctness no lower, better on at least one of the two, or on citation or ask-back, by more than repeats of the same setup differ, and a median API-equivalent cost per question of at most **twice** today's (Ajay decides this number). If two setups qualify, the simpler one wins. "Keep one agent" is a valid result.

**What is recorded per question,** all on this machine:

| | Eval runs | Ajay's own use in Claude Code | Claude Desktop |
|---|---|---|---|
| Tokens and API-equivalent cost | Yes. The total includes the agents | Yes, from Claude Code's telemetry | No: the app doesn't tell a connector |
| The same per agent | Tokens, if the first trial confirms it | Yes, with the agent's name | There are none |
| Time | Yes | Yes | Only of each query |
| Tool calls | Yes, and which agent made them | Yes | Queries only, in the query log (ADR-0035) |
| Use of the plan's limits | Before and after a run, read by hand | The percentage Claude Code last showed | No |

- **Nobody can say how much of the plan one question used.** Claude Code gives a percentage of the 5-hour and the weekly limit, for everything the account does. The cost is an estimate at API prices, not a bill.
- **For own use:** `make chat` starts Claude Code with a chosen setup, and a small receiver on this machine writes one line per question to `data/usage.jsonl`. It keeps numbers, tool and agent names; never the question, the answer or the account's email address, which the telemetry carries.

## Alternatives considered

- **An agent for validation and tests,** as first suggested. See above: code does it better.
- **Agents started by the copilot's server,** with `claude -p`. It would work from Claude Desktop too, but each answer would wait for several new processes, nothing would show the user what they do, and it only runs where Claude Code is signed in.
- **The Claude API or Agent SDK with a key.** Ajay doesn't want a key or a second bill (ADR-0023).
- **Only a checking agent, without the split.** One more setup means about another full run of the plan's usage. `split` records what its checker changed and whether that was right, which shows its worth.
- **A cheaper model for the simple agents.** Promising for cost, but it changes two things at once. After this comparison, and after Sonnet against Haiku (#39).
- **Claude Code's transcript files as the source for own use.** They are written with a delay, and the telemetry's fields are documented.

## Consequences

- `split` probably costs a multiple of `single`. A trial with 2 evals comes first, and the full run only after Ajay's yes to its estimate.
- The setups run in Claude Code only. For colleagues without a terminal, they could become a plugin, where Claude Code ignores an agent's own hooks, MCP servers and permission mode, so that needs its own design.
- `checked` could close the label gap that keeps Phase 2 open, in Claude Code. Claude Desktop would still rely on the instructions.
- Checked in [Claude Code's docs](https://code.claude.com/docs/en/sub-agents) on 2026-12-29, not tried: the lead limited to its three agents, a tool list per agent, hooks in `claude -p`, and the tokens of each agent. The first trial has to confirm them.
