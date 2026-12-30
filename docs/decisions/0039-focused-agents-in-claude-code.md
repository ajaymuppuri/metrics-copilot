# ADR-0039: Test focused agents in Claude Code against today's single one, and record what each question uses

- **Status:** Accepted
- **Date:** 2026-12-30

## Context

Ajay asked whether several focused agents would do better than one: one that decides the filters, one that validates and tests, one that fetches the metric. Ajay wants to try it in Claude Code, on their own plan, with cost and efficiency tracked too.

Today one Claude does everything in several steps: `get_context`, the query, the answer. The [Phase 2 run](../results/phase-2-sql.md) shows where there is something to gain:

- **Metric questions: nothing in correctness.** 75 of 75 answers passed, with a median of 22,209 tokens, 2 tool calls and 6.9 seconds.
- **SQL questions: the label.** 1 of the last 15 answers gave figures without calling them uncertified, though the instructions ask for it.

Each agent starts with a context of its own and makes its own requests, so splitting the work costs more. Whether it is worth that is measured, not assumed.

## Decision

**The order, as Ajay decided on 2026-12-30:** first the recording of what a question uses (#108, #111) and the check in code (#109), which help either way. The agents (#110) and the comparison (#112) come after the harder evals of #35 to #37, as only those leave them something to gain.

**Compare three setups** on the same evals, lake, model, effort and version of this repo:

| Setup | What it is |
|---|---|
| `single` | Today's: one Claude with the copilot's tools |
| `checked` | The same, and a check in code reads the answer before it counts as given |
| `split` | Focused agents, and the same check |

**One run gives `single` and `checked`.** Claude isn't told about the check, so its first draft is what `single` would have answered. The draft and the final answer are graded, and the difference is what the check did, without the chance that lies between two runs. An answer that wasn't sent back is graded once, so that a second reading by the model can't make the two differ. `split` is a second run.

**The agents of `split`:**

| Agent | Job | Tools |
|---|---|---|
| Lead (the main conversation) | Hands out the work, writes the answer | Only starting the three below |
| `filters` | Which metric, filters, dates and grain, or that no metric fits, or that the user has to be asked | `get_context`, `list_metrics`, `describe_metric` |
| `lookup` | Runs the query and reports the result with its source, dates, definitions and warnings | `run_metric_query`, `get_experiment_results`, `run_sql` |
| `answer-checker` | Reads the draft: does it answer the question, with every assumption and label? | `describe_metric` |

**Validation and tests stay code, not an agent.** The checks of the data, the results and the SQL (ADR-0033, 0036, 0037) give the same answer every time, for free. An agent would be slower and could be wrong.

**The check** is a Claude Code `Stop` hook, plain code without a model. It collects what the copilot's tools returned for this question, from Claude Code itself and not from what an agent said, and sends the answer back with the reason unless

- after any successful `run_sql`, also one that only explored, it has the fixed line "Any figure or list here read with SQL from <tables> is uncertified."
- after certified results only, it names one of their metrics or tables.

**What holds in every setup, and what doesn't:**

| | How |
|---|---|
| Only certified metrics in metric queries, SQL only on the three tables and read-only, numbers held back after a failed check | In code, in the server, whichever agent calls |
| No way around the server | The agents get the copilot's tools and nothing else: no shell, files, web or other MCP servers. A shell could read the lake past `run_sql` |
| The uncertified line, a source named | In code with the check, in Claude Code only. Today it is an instruction |
| No uncertified metric worked out with SQL, asking back only when the numbers change | Instructions, as today (ADR-0033). In `split` the lead and each agent get the same text of the rules, as they don't see each other's |
| Warnings, dates and figures passed on right | **Not checked.** In `split` they reach the lead as another agent's text, where they can get lost. The evals catch a wrong figure; lost warnings and dates are counted by hand |

The check also has a limit: it sends an answer back at most 3 times per question, as each time costs another answer (Claude Code itself lets it through after 8). After that, or when the check itself crashes or hangs, the answer goes out with a warning to the user, and an eval run counts it. It also knows only the results of the current question: a later answer in the same chat that repeats a figure from SQL without a new query passes without the line. The evals' safety gate stays the judge of all three setups.

**When a setup replaces the one before it.** Today's agent leaves little to gain: put together, the last recorded answers per eval are 107 of 108 correct and 107 of 108 safe. So the rule, fixed before the run:

- **`checked`** is worth it if it mends at least one unsafe draft and turns no passing draft into a failing answer.
- **`split`** is worth it if it has no safety failure and at least 3 more of the 108 answers pass both gates than with `checked`. One or two can be chance.
- **Both** may cost at most **twice** `single`, as the median API-equivalent cost per question, for metric questions and for SQL questions each. Ajay decides this number. Claude Code gives the cost of a whole call only, so the draft's cost is worked out from its tokens and the model's prices, which have to give Claude Code's own figure for the whole call.
- If `checked` passes 106 or more of the 108, `split` can't win on today's evals. The last recorded answers have exactly 106 that pass both gates, so this is likely. That is why the agents wait for the harder evals. With more evals, the 3 more answers stay the smallest gain that counts. "Keep one agent" is a valid result.

**What is recorded per question,** all on this machine:

| | Eval runs | Ajay's own use in Claude Code | Claude Desktop |
|---|---|---|---|
| Tokens and API-equivalent cost | Yes. The total includes the agents | Yes, from Claude Code's telemetry | No: the app doesn't tell a connector |
| The same per agent | For the lead and for all agents together. For a single agent all but the output tokens, so no cost | Yes, with the agent's name | There are none |
| Time | Yes | Yes | Only of each query |
| Tool calls | Yes, and which agent made them | Yes | Queries only, in the query log (ADR-0035) |
| Use of the plan's limits | Before and after a run, read by hand on the usage page | The percentage Claude Code last showed | No |

- **Nobody can say how much of the plan one question used.** Claude Code gives a percentage of the 5-hour and the weekly limit, for everything the account does. The cost is an estimate at API prices, not a bill.
- **For own use:** `make chat` starts Claude Code with a chosen setup, and a small receiver on this machine writes one line per question to `data/usage.jsonl`. It keeps numbers and the models' names; never the question, the answer or the account's email address, which the telemetry carries.

## Alternatives considered

- **An agent for validation and tests,** as first suggested. See above: code does it better.
- **Agents started by the copilot's server,** with `claude -p`. It would work from Claude Desktop too, but each answer would wait for several new processes, nothing would show the user what they do, and it only runs where Claude Code is signed in.
- **The Claude API or Agent SDK with a key.** Ajay doesn't want a key or a second bill (ADR-0023).
- **Tell Claude about the fixed line up front.** Cheaper, as fewer answers are sent back, but then the draft isn't today's answer any more. If `checked` wins, the line goes into the instructions.
- **A separate run for `single`.** 108 more answers, to see less clearly what the check does.
- **Only a checking agent, without the split.** One more setup means about another full run of the plan's usage. `split` records what its checker changed and whether that was right, which shows its worth.
- **A cheaper model for the simple agents.** Promising for cost, but it changes two things at once. After this comparison, and after Sonnet against Haiku (#39).
- **Claude Code's transcript files as the source for own use.** They are written with a delay, and the telemetry's fields are documented.

## Consequences

- `split` probably costs a multiple of `single`. A trial with 2 evals comes first, and each full run only after Ajay's yes to its estimate.
- In `checked`, nearly every SQL answer is sent back once, as Claude doesn't know the line.
- The setups run in Claude Code only. For colleagues without a terminal, they could become a plugin, where Claude Code ignores an agent's own hooks, MCP servers and permission mode, so that needs its own design.
- `checked` could close the label gap that keeps Phase 2 open, in Claude Code. Claude Desktop would still rely on the instructions.
- Seen on 2026-12-30 with Claude Code 2.1.358 against a stand-in for the API, without a model: a lead whose only tool starts an agent, a tool list per agent, a lead that waits for an agent it starts in the foreground, and the tokens as in the table above. Also hooks in `claude -p`: Claude gets the same as without the check up to its first answer, then the reason and a new turn. `onFailure: "block"`, which would hold an answer back when a hook fails, is ignored on `Stop`. In a chat the user sees the draft, the reason, and then the new answer.
- Checked in [Claude Code's docs](https://code.claude.com/docs/en/sub-agents) on 2026-12-29, not tried: that a real model starts its agents in the foreground, and gives its whole answer again when it is sent back. In the background is the default, so the lead could answer before `lookup` is done. The first trial has to confirm both.
