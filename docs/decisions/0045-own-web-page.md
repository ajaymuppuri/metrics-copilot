# ADR-0045: A web page on Ajay's own computer

- **Status:** Accepted by Ajay on 2026-12-31. It supersedes the part of [ADR-0006](0006-interface-claude-plus-mcp.md) that makes Claude the only place to ask
- **Date:** 2026-12-31. Changed on 2027-01-01: Ajay tried the first step, asked for follow-ups that become a thread, and chose to have conversations saved. Then Ajay asked for charts in place of tables, and for pies

## Context

ADR-0006 dropped a custom app: it was a lot to build and didn't test the context engine. Since then the engine and its evals work, and Ajay asked for things that Claude's apps don't show: the SQL beside each answer, what a question used, and charts. On 2026-12-31 Ajay asked for a UI that keeps using the Claude plan, and chose an own web page over views inside Claude.

Much of it exists. `make eval` starts Claude Code for a question, follows each step and has code check the answer ([ADR-0039](0039-focused-agents-in-claude-code.md)). Every result says whether it is certified, its source, its latest day and its warnings.

## Decision

**`make web` starts a small server on this computer and prints its address.** The page has a conversation with the copilot. It is for one person, the one who started it. `make web USER_ID=<user>` says who asks, as in `make chat`, so that a team's own definition of a word is used.

**Claude Code answers, signed in by its user.** The server starts the installed, unmodified `claude`, as `make chat` and `make eval` do. The page has no sign-in and never sees a password, token or key. If `claude` isn't signed in with a plan, the page says how to do that in a terminal. Claude Code's [terms](https://code.claude.com/docs/en/legal-and-compliance) allow a person to sign in to the unmodified program with their own subscription. They don't allow an app to offer that sign-in to others or to send others' questions through one plan. So the page is never hosted, and a colleague would run their own copy with their own sign-in. The terms also say that developers who build products or services on Claude should use an API key, and that a plan's limits assume ordinary, individual use. A page for oneself fits that as we read it, but the terms don't name this case. Accepting this plan accepts that reading.

**What the page shows:**

| Part | Where it comes from |
|---|---|
| The question, and a button to stop | The user |
| The steps while Claude works: "compares one-off purchases of two periods" | Claude Code's events, put in words by code |
| The answer, once the check in code has passed it. If it didn't pass, the page says so | Claude Code, with `SETUP=checked` |
| **Certified** or **uncertified**, the metric or table, and the latest day of the data, on each result. The answer as a whole is uncertified if any result of its own question is. If only an earlier one was, it says "may use uncertified figures from earlier in this conversation" | The results. Not Claude's text |
| Every warning, such as missing days, and every number held back after a failed check | The results and their errors, so also when Claude leaves one out |
| The numbers of every query, under its step, with the last one open: as a chart where one fits, or else as a table | The results. A comparison shows both periods and the biggest movers, an A/B test its versions and the differences. One too long for Claude shows its error |
| The SQL of each query, folded | The results. A comparison's result has none, so its SQL comes from the server's query log. An A/B test has no SQL, and the page says so |
| Seconds, tokens and the cost at API prices, marked as not what the plan is charged | Claude Code's result. A stopped question has none, so only its seconds are shown. If Claude Code went over to paid credits, the page stops it and says that what was sent by then may be billed |

**Code draws the charts, from the rows and by fixed rules.** Claude neither chooses nor draws them, so a chart can't differ from the numbers. Where one fits, it stands in place of the table, which is folded below it. The first plan showed both; Ajay asked for charts instead of tables on 2027-01-01.

| Result | What is shown |
|---|---|
| One value for each day, week, month, quarter or year | A line. A date without a row is a gap, not a zero |
| The same, split by one breakdown of up to 5 parts | A line for each part |
| The same with more parts | For up to 3 periods bars, with the periods beside each other. For more periods the 5 highest lines, and the chart says so |
| One value for each part of one breakdown, up to 20 | Bars, the biggest first |
| A comparison | Both periods beside each other, for the whole and for what changed most |
| Several metrics in one result, up to 4 | A chart for each, as their units can differ |
| Anything else: one row, two breakdowns, an A/B test, a cut-off result, dates that leave open what is missing, amounts by currency that SQL reads unconverted | The table |

- Of a result that was cut off, only "the three biggest" and the like get bars: a query with a limit, in the order of the metric that is drawn.
- A gap shows only between two dates. What is missing at the start or the end of a result, the warnings have to say.
- Lines differ by their dashes as well as their colour.
- Each scale starts at zero, so that no difference looks bigger than it is.
- The label, source and warnings stay above the chart, as above a table.
- An A/B test stays a table: bars of its rates would hide how uncertain a difference is. So does any result by variant.
- **The user can ask for pies, bars or lines.** Code reads the kind from the question's words. Where it doesn't fit, the result has its usual chart and says why. Ajay asked for a pie on 2027-01-01 and got Mermaid code from Claude, which the page shows as text. So Claude is now told that the page draws the charts. It is told so with each question, as Claude Code keeps the system prompt that a conversation began with. That and the day are all that it is told on the page and not in an eval. If Claude still answers a wish for a chart without looking anything up, the page draws the last numbers below the answer.
- **A pie is only for parts that make a whole,** one pie for each of up to 3 periods: no number below zero, none that is missing, no cut-off result, and only values that add up. Of a certified metric the graph says whether they do. An SQL column has to be a plain sum or count. The 7 biggest parts, over all the pies, have a slice, and the others share "Other". A pie never comes unasked, as close shares are easier to compare as bars.
- **"Show that as a pie" draws the last numbers again,** with their label, source and warnings. Code does it without Claude, if the question plainly holds nothing but that, so Claude doesn't know of it. Any other question for a chart goes to Claude, which queries.
- A table that Claude writes into its answer stays one. It is Claude's text, and not a result.
- Charts aren't saved with a conversation. They follow from its rows, so older conversations show them too.

**The four rules hold as everywhere:** the copilot's server enforces them, whoever asks. Claude gets the copilot's tools and no others, so no files, shell or web.

**How it is built:**

- `packages/web/`: a server with Python's standard library, as the receiver of `make chat` is, and one page of HTML, CSS and JavaScript without a framework or a build step. No new dependency, and nothing is loaded from the internet.
- It starts Claude through `packages/evals/claude.py`, with the server entry of `make chat`, with the limits that are there: no API key, no other tools, a stop when the plan's limit is reached or paid credits would be used.
- It reads the events with the eval runner's recorder. So the page and the evals ask in the same way, apart from the sentences on charts, and an eval run with `SETUP=checked` says something about the page. None is recorded yet.
- What a question used goes to `data/usage.jsonl`, numbers only, as from `make chat`. The share of the plan's limits stays empty there, as Claude Code gives it only in a terminal. The server's query log, `data/queries.jsonl`, gets each query with its arguments and SQL, as it does today. Each question first gets a log file of its own, so that the page knows which lines are its own. They are then added to the user's log.
- Claude's text is Markdown. Code turns a short list of it (bold, code, lists, tables) into page elements, without links, images or HTML.

**Only this computer can use it.** The server listens on 127.0.0.1 only. Other websites open in the same browser can still try to reach it, so it also

- refuses any other host name or origin, and any request without a secret that is new on each start. The secret stands after `#` in the printed address, which browsers don't send, and goes into a header of each request, not into a cookie;
- changes something only on a POST, of limited size;
- sends headers that let the page load nothing but its own files, and no other site show it in a frame;
- answers one question at a time, however many tabs are open.

Text from Claude and from the data is never run as HTML.

**Conversations are saved on this computer, until the user deletes them.** The first plan deleted them with the page. After trying it, Ajay wrote: "I need to remember the question and its answer", and chose to keep them.

- The page lists them, the last used first. An opened one shows each question with its answer, steps, numbers, warnings and SQL, as they were shown then, with the time it was asked. They aren't asked again, so an old answer has the data of its day.
- Each is one file in `data/web-threads/`, which git ignores and only its user can read. With `USER_ID` each user sees only their own, as a word can mean another metric to another team.
- **An opened one can take new questions.** Claude Code needs its own copy for that, in its folder in the user's home, and deletes it by itself after a while, by default 30 days. Then the page says that it can only be read.
- Deleting one on the page deletes both. The query log and `data/usage.jsonl` keep their lines, as for every question.

**A follow-up is a `claude -p --resume --fork-session` of the last answer.** Claude gets the whole conversation, and the check reads the new answer alone. The fork is a copy, so a question that was stopped or failed leaves nothing behind: it stays on the page, which says that Claude doesn't remember it, and the next one goes on from the last answer. Once there is a new copy, the old one is deleted. Claude Code counts tokens and cost for the whole conversation, so the page takes off what it had counted before.

**An answer without a query says so.** "What share is that?" can be answered from the conversation, without a result to label. The page then says that its figures come from earlier, with the source and the warnings they had there. An answer with a query of its own can mix in an earlier figure too, which code can't tell. So the page says that it may, if an earlier answer had warnings or was uncertified.

## The order

| Step | What it gives |
|---|---|
| 1. Ask and see ([#128](https://github.com/ajaymuppuri/metrics-copilot/issues/128)) | One question at a time with everything in the table above, except charts |
| 2. Follow-up questions ([#129](https://github.com/ajaymuppuri/metrics-copilot/issues/129)) | A conversation, saved on this computer. Needed soon, as Claude asks back when "revenue" can mean two metrics |
| 3. Charts ([#130](https://github.com/ajaymuppuri/metrics-copilot/issues/130)) | The kinds above, in place of the table. Pies and more than five parts came with [#139](https://github.com/ajaymuppuri/metrics-copilot/issues/139) |

Each step is usable and has its own issue and pull request. Not part of it: dashboards ([ADR-0014](0014-conversational-dashboards.md)), users and teams with real sign-in, access from another device.

Tests use the stand-in for `claude` that the evals have, so they cost nothing. Trying the page with real questions uses Ajay's plan, and waits for a yes.

## Alternatives considered

- **Views inside Claude,** drawn by the copilot's server. No page to build and it works in Claude Desktop, but Claude's app decides what is shown around them, there is no check of the answer in code, and a connector doesn't learn what a question used. Ajay chose the page.
- **The Claude API or the Agent SDK with a key.** Better suited to an app for many users, but a second bill. Ajay wants to use the plan ([ADR-0023](0023-evals-on-the-plan.md)).
- **A web framework, such as FastAPI with React, or Streamlit.** Quicker for a large app. This is one page, and each adds many packages to keep up to date.
- **Let Claude draw the charts.** More kinds of charts, but code would have to run what Claude wrote, and a chart could show other numbers than the metric.
- **One running `claude` for the whole conversation** (`--input-format stream-json`). Nothing stored on disk, but the runner, the recorder and the check are all made for one process per question.
- **Show the first draft while the check reads it.** Faster to read, but a figure could stand there for some seconds without its label.
- **Only a terminal,** as `make chat` is. It has the check and the log, but no tables, charts or folded SQL.

## Consequences

- Claude Desktop goes on working with the same server. The page adds the check, the cost and the charts, and Claude Desktop keeps everything else Claude can do.
- The page depends on the events of Claude Code, which can change with a new version. The eval runner depends on them too, so its tests would notice.
- A question takes as long as today or longer: in the last run about 7 seconds for a metric question and 11 for one with SQL, and the check sends most SQL answers back once. The steps show that something happens.
- It uses the same plan limits as all other use of Claude.
- The questions, answers and numbers of each conversation are on this computer as plain text, in two places: `data/web-threads/` and Claude Code's own folder. After a crash in the middle of a question, Claude Code's copy of that question stays until its own clean-up.
- A follow-up uses more tokens than a first question, as Claude reads the conversation again. A new conversation is cheaper for a new topic.
- Tried on 2026-12-31 with Claude Code 2.1.358 and a small stand-in for the API, without a model (`tests/test_resume.py`): `claude -p --resume` goes on with the conversation, the check reads the follow-up's answer too, the tokens and the cost are of the whole conversation, and the conversation is one file in Claude Code's folder. On 2027-01-01 the same with `--fork-session`: the copy it goes on from stays as it was and can be deleted afterwards, and nothing of this repo, its branch or Claude Code's own notes on it reaches Claude.
