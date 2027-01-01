# Plan

Epic: [#1](https://github.com/ajaymuppuri/metrics-copilot/issues/1). Each phase is a sub-issue, ends usable, and is measured against the previous eval run. Why it's split this way: [ADR-0011](decisions/0011-pace-and-phasing.md).

| Phase | Issue | Delivers | Status |
|---|---|---|---|
| 0 | [#2](https://github.com/ajaymuppuri/metrics-copilot/issues/2) | Eval harness, ~20 reviewed evals kept in sync with metrics-platform, baseline on its MCP server as it is today | Done: [baseline](results/phase-0-baseline.md) |
| 1 | [#3](https://github.com/ajaymuppuri/metrics-copilot/issues/3) | Context engine: knowledge graph, column docs, glossary, `get_context`, citations, team-aware definitions | Done: [results](results/phase-1-context.md) |
| 2 | [#4](https://github.com/ajaymuppuri/metrics-copilot/issues/4) | Governed SQL tool on `core_metrics` | Built. Safety gate not passed yet: [results](results/phase-2-sql.md) |
| 3 | [#5](https://github.com/ajaymuppuri/metrics-copilot/issues/5) | ~50 evals, Sonnet vs Haiku, context pruning, one agent vs several, usage per question | Started: [usage per question](#one-agent-or-several) |
| 4 | [#6](https://github.com/ajaymuppuri/metrics-copilot/issues/6) | More sources in the knowledge graph, first product use linked to revenue | Started: [the plan](decisions/0040-linking-product-to-revenue.md) |
| 5 | [#131](https://github.com/ajaymuppuri/metrics-copilot/issues/131) | An own web page to ask questions, on the Claude plan | Started: [the plan](decisions/0045-own-web-page.md) |

## Phase 0: harness and baseline

Measure how well Claude answers with today's 5 metrics-platform tools, before adding any context.

- Python harness that runs Claude Code, on the user's plan, with the same MCP tools users get in Claude ([ADR-0023](decisions/0023-evals-on-the-plan.md)).
- Eval format: question, the reference query a right answer rests on or the expected behaviour, category (metric, experiment, trap, out-of-scope), review status.
- ~20 evals drafted by Claude from metric definitions and known traps, reviewed by Ajay ([ADR-0009](decisions/0009-eval-authoring.md)).
- Grading per [ADR-0010](decisions/0010-grading.md); a report per run that can be diffed.
- Runs on the lake metrics-platform builds, never a copy; an answer is right when its query returns the reference query's rows ([ADR-0017](decisions/0017-connect-never-replicate.md)).
- Everything specific to metrics-platform in `deployments/metrics-platform/`; the harness itself stays generic ([ADR-0016](decisions/0016-deployment-folder-and-eval-sync.md)).
- Eval sync, below.
- **Done when:** one command runs the set and writes a report; evals are approved; the baseline run is committed; the sync workflow has run once.

### Keeping evals in sync with metrics-platform

Evals run against a pinned metrics-platform commit. Every Monday, or when Ajay clicks "Run workflow", a workflow here looks for new commits and opens one pull request that moves the pin. It lists the evals whose reference queries no longer work and the metrics that changed. Ajay fixes or approves the evals there and merges ([ADR-0016](decisions/0016-deployment-folder-and-eval-sync.md)). metrics-platform isn't touched, and no eval run starts by itself.

| Issue | Delivers |
|---|---|
| [#54](https://github.com/ajaymuppuri/metrics-copilot/issues/54) | A free check of every reference query against metrics-platform, also in CI |
| [#55](https://github.com/ajaymuppuri/metrics-copilot/issues/55) | `make platform-diff` and the workflow that opens the pull request |

The baseline doesn't wait for #55.

## Phase 1: context engine

Give Claude just enough context to answer correctly and cite its source.

- Knowledge graph in DuckDB from the dbt manifest, MetricFlow and metrics-platform's ADRs ([ADR-0008](decisions/0008-knowledge-graph.md)).
- Column descriptions; a glossary starting with "revenue", "conversion" and "org".
- This repo's MCP server, building on metrics-platform's tools, adding `get_context` ([ADR-0006](decisions/0006-interface-claude-plus-mcp.md)).
- Team-aware definitions, below.
- **Done when:** the graph builds with one command; `get_context` returns relevant nodes; the server works in Claude Desktop; the same "revenue" question gives a Finance and a Sales user their own metric; an eval rerun is compared with the baseline.

### Team-aware definitions

"Revenue" means `net_revenue` to Finance and `gross_billed_revenue` to Sales. When the server knows the asker's team, it answers with that team's certified metric and says so; otherwise it asks back ([ADR-0015](decisions/0015-team-aware-definitions.md)). Teams and users are dummies for now.

| Issue | Delivers |
|---|---|
| [metrics-platform#75](https://github.com/ajaymuppuri/metrics-platform/issues/75) | The one list of teams, and a team owner on every metric. Done |
| [#48](https://github.com/ajaymuppuri/metrics-copilot/issues/48) | Teams and metric owners in the graph, read from metrics-platform |
| [#49](https://github.com/ajaymuppuri/metrics-copilot/issues/49) | User to team: a config stub, to be replaced by OAuth and identity-provider groups |
| [#50](https://github.com/ajaymuppuri/metrics-copilot/issues/50) | Team readings in the glossary and `get_context`; answers state the team they assumed |
| [#51](https://github.com/ajaymuppuri/metrics-copilot/issues/51), [#52](https://github.com/ajaymuppuri/metrics-copilot/issues/52) | Evals that ask the same question as two teams, reviewed by Ajay |

Not included: access rules per team. They need real sign-in first.

## Phase 2: governed SQL

Answer non-metric questions without inventing metrics ([ADR-0004](decisions/0004-never-invent-metrics.md), [ADR-0005](decisions/0005-sql-scope-core-metrics.md)).

- Read-only SQL tool, allow-listed to the three `core_metrics` tables (five since Phase 4), enforced in the server; answers labelled *uncertified*.
- Requests for uncertified metrics (MRR, churn) are refused or redirected.
- **Done when:** out-of-scope queries are rejected, with tests; SQL-path evals are approved and pass the safety gate.

## Phase 3: more evals, model comparison, pruning

- Grow to ~50 reviewed evals: done, 70 are approved.
- Run on Sonnet and Haiku ([ADR-0007](decisions/0007-model-choice.md)).
- Pruning loop: drop or shrink context that doesn't improve results or save tokens.
- **Done when:** the comparison and at least one pruning pass are written up with before/after numbers.

### One agent or several

Ajay asked whether focused agents answer better than one, and wants to try it in Claude Code, with cost and efficiency in view. The decision is [ADR-0039](decisions/0039-focused-agents-in-claude-code.md): today's single agent against the same with a check in code, and against a split into agents for filters, lookup and checking the answer. All on the plan, without an API key.

| Issue | Delivers |
|---|---|
| [#108](https://github.com/ajaymuppuri/metrics-copilot/issues/108) | Tokens, cost and tool calls per agent in eval runs |
| [#109](https://github.com/ajaymuppuri/metrics-copilot/issues/109) | A check in code that reads each answer before the user gets it (`checked`) |
| [#110](https://github.com/ajaymuppuri/metrics-copilot/issues/110) | The focused agents (`split`) |
| [#111](https://github.com/ajaymuppuri/metrics-copilot/issues/111) | `make chat`, and a local log of what each question uses |
| [#112](https://github.com/ajaymuppuri/metrics-copilot/issues/112) | The comparison and its write-up, on Ajay's plan and only after a yes |

Ajay decided the order on 2026-12-30: #108, #109 and #111 first, which don't wait for the end of Phase 2. #110 and #112 wait for the harder evals of #35 to #37: on today's 36, one agent already passes nearly everything.

## Phase 4: more graph sources

Ingest code, events, telemetry or query logs into the same node/edge schema, so Claude can answer "why" and "where does this come from". Add evals for each source only when they show a gain.

**The first source, decided on 2026-12-30:** product use and a log of product changes, linked to revenue by account, to answer questions such as "why did this unit's purchases fall?". It starts with a tool that compares two periods on today's data (#118, done). The product data is in metrics-platform (#119, done). A file says which metric can move which, and SQL may read the two new tables (#43). The evals come next (#44). The design and the order: [ADR-0040](decisions/0040-linking-product-to-revenue.md).

**Decided on 2026-12-31:** test data from July 2026 instead of November, with problems in the business and in the data whose true answer is known ([ADR-0042](decisions/0042-history-from-july-with-messy-data.md)).

**Decided on 2027-01-01:** when rows are missing, the copilot looks by itself into how far the gap goes, and learns new checks from the questions Ajay asks after it ([ADR-0046](decisions/0046-look-into-missing-rows.md)).

## Phase 5: an own web page

A page on Ajay's own computer that asks the copilot through Claude Code, on the plan. It shows the steps, what is certified, the source, the SQL, warnings, charts and what a question used. The decision is [ADR-0045](decisions/0045-own-web-page.md).

| Issue | Delivers |
|---|---|
| [#128](https://github.com/ajaymuppuri/metrics-copilot/issues/128) | `make web`: one question at a time, with everything but charts |
| [#129](https://github.com/ajaymuppuri/metrics-copilot/issues/129) | Follow-up questions, in conversations that are saved on this computer |
| [#130](https://github.com/ajaymuppuri/metrics-copilot/issues/130) | Charts in place of tables, drawn by code from the results |

## Future: not scheduled

Ideas worth keeping that are not committed work. They have no issue and are not part of the epic. Don't build them until Ajay schedules them.

### Conversational dashboards

Ask Claude for a dashboard instead of building it in a BI tool, for example "a weekly net revenue dashboard by country". Proposed design and open questions: [ADR-0014](decisions/0014-conversational-dashboards.md).

- Dashboards are saved as specs (metrics, filters, time grain, chart type) and re-run when opened, so they don't go stale like a one-off chart.
- Every tile follows the same rules as an answer: a certified metric, or `core_metrics` SQL labelled *uncertified*, with its source cited.
- **Open:** view them in Claude artifacts, or in a light viewer served by this repo. A viewer would revisit the "no custom app" decision in [ADR-0006](decisions/0006-interface-claude-plus-mcp.md).
- **Depends on:** Phase 2 (governed SQL).

### The query in a UI

Ajay wants to see the query behind an answer in a UI, not only in the log ([`data/queries.jsonl`](claude-setup.md#the-query-log)), which already has a line per query for it.
