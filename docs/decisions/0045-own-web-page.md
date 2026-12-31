# ADR-0045: A web page on Ajay's own computer

- **Status:** Proposed. Nothing is built until Ajay accepts it. Then it supersedes the part of [ADR-0006](0006-interface-claude-plus-mcp.md) that makes Claude the only place to ask
- **Date:** 2026-12-31

## Context

ADR-0006 dropped a custom app: it was a lot to build and didn't test the context engine. Since then the engine and its evals work, and Ajay asked for things that Claude's apps don't show: the SQL beside each answer, what a question used, and charts. On 2026-12-31 Ajay asked for a UI that keeps using the Claude plan, and chose an own web page over views inside Claude.

Much of it exists. `make eval` starts Claude Code for a question, follows each step and has code check the answer ([ADR-0039](0039-focused-agents-in-claude-code.md)). Every result says whether it is certified, its source, its latest day and its warnings.

## Decision

**`make web` starts a small server on this computer and prints its address.** The page has a conversation with the copilot. It is for one person, the one who started it.

**Claude Code answers, signed in by its user.** The server starts the installed, unmodified `claude`, as `make chat` and `make eval` do. The page has no sign-in and never sees a password, token or key. If `claude` isn't signed in with a plan, the page says how to do that in a terminal. Claude Code's [terms](https://code.claude.com/docs/en/legal-and-compliance) allow a person to sign in to the unmodified program with their own subscription. They don't allow an app to offer that sign-in to others or to send others' questions through one plan. So the page is never hosted, and a colleague would run their own copy with their own sign-in.

**What the page shows:**

| Part | Where it comes from |
|---|---|
| The question, and a button to stop | The user |
| The steps while Claude works: "compares one-off purchases of two periods" | Claude Code's events, put in words by code |
| The answer, once the check in code has passed it. If it didn't pass, the page says so | Claude Code, with `SETUP=checked` |
| **Certified** or **uncertified**, the metric or table, and the latest day of the data | The results. Not Claude's text |
| Every warning, such as missing days | The results, so also when Claude leaves one out |
| The numbers as a table, and as a chart where one fits | The rows of the results |
| The SQL of each query, folded | The results, and for a comparison the server's query log |
| Seconds, tokens, cost at API prices, and that nothing was charged | Claude Code's result |

**Code draws the charts, from the rows and by fixed rules:** days, weeks or months give a line, one breakdown gives bars, a comparison gives both periods beside each other. Anything else stays a table. Claude neither chooses nor draws them, so a chart can't differ from the numbers.

**The four rules hold as everywhere:** the copilot's server enforces them, whoever asks. Claude gets the copilot's tools and no others, so no files, shell or web.

**How it is built:**

- `packages/web/`: a server with Python's standard library, as the receiver of `make chat` is, and one page of HTML, CSS and JavaScript without a framework or a build step. No new dependency, and nothing is loaded from the internet.
- It starts Claude through `packages/evals/claude.py`, with the limits that are there: no API key, no other tools, a stop when the plan's limit is reached or paid credits would be used.
- It reads the events with the eval runner's recorder. So the page and the evals ask in the same way, and an eval run says something about the page.
- Questions are logged as in `make chat`: numbers only. The conversation is gone when the page is closed.

**Only this computer can use it.** The server listens on 127.0.0.1 only. Other websites open in the same browser can still try to reach it, so it also refuses any other host name or origin, and any request without the secret in the address that `make web` prints. Text from Claude and from the data is shown as text, never run as HTML.

## The order

| Step | What it gives |
|---|---|
| 1. Ask and see ([#128](https://github.com/ajaymuppuri/metrics-copilot/issues/128)) | One question at a time with everything in the table above, except charts |
| 2. Follow-up questions ([#129](https://github.com/ajaymuppuri/metrics-copilot/issues/129)) | A conversation. Needed soon, as Claude asks back when "revenue" can mean two metrics |
| 3. Charts ([#130](https://github.com/ajaymuppuri/metrics-copilot/issues/130)) | The three fixed kinds |

Each step is usable and has its own issue and pull request. Not part of it: saved conversations, dashboards ([ADR-0014](0014-conversational-dashboards.md)), users and teams with real sign-in, access from another device.

Tests use the stand-in for `claude` that the evals have, so they cost nothing. Trying the page with real questions uses Ajay's plan, and waits for a yes.

## Alternatives considered

- **Views inside Claude,** drawn by the copilot's server. No page to build and it works in Claude Desktop, but Claude's app decides what is shown around them, there is no check of the answer in code, and a connector doesn't learn what a question used. Ajay chose the page.
- **The Claude API or the Agent SDK with a key.** Better suited to an app for many users, but a second bill. Ajay wants to use the plan ([ADR-0023](0023-evals-on-the-plan.md)).
- **A web framework, such as FastAPI with React, or Streamlit.** Quicker for a large app. This is one page, and each adds many packages to keep up to date.
- **Let Claude draw the charts.** More kinds of charts, but code would have to run what Claude wrote, and a chart could show other numbers than the metric.
- **Show the first draft while the check reads it.** Faster to read, but a figure could stand there for some seconds without its label.
- **Only a terminal,** as `make chat` is. It has the check and the log, but no tables, charts or folded SQL.

## Consequences

- Claude Desktop goes on working with the same server. The page adds the check, the cost and the charts, and Claude Desktop keeps everything else Claude can do.
- The page depends on the events of Claude Code, which can change with a new version. The eval runner depends on them too, so its tests would notice.
- A question takes as long as today, about 7 seconds for a simple one in the last run, and longer for an investigation. The steps show that something happens.
- It uses the same plan limits as all other use of Claude.
- Read in Claude Code's docs on 2026-12-31, not tried: one running `claude -p` takes several questions (`--input-format stream-json`). Step 2 tries it first against the stand-in for the API. If the check doesn't work there, each follow-up starts a new `claude` with the conversation so far.
