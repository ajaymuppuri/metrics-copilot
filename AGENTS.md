# AGENTS.md

Rules for AI agents (and people) working in this repo. Read this file, then [`docs/README.md`](docs/README.md), before making changes.

## What this project is

**Metrics Copilot** lets non-technical business teams ask questions in Claude about the metrics in [ajaymuppuri/metrics-platform](https://github.com/ajaymuppuri/metrics-platform), and proves with evals that the context we give Claude is good.

It has two parts:

1. **An eval harness** that defines what a good answer is (golden questions and answers) and measures every change against it.
2. **A context engine**: an MCP server, used as a connector in Claude, that gives Claude *just enough* context (a lightweight knowledge graph, glossary, column docs) and a governed SQL fallback.

The idea comes from the Data Engineering Podcast episode "What context really means in data engineering and AI" ([notes](docs/background/podcast-notes.md)).

Work is tracked in epic [#1](https://github.com/ajaymuppuri/metrics-copilot/issues/1), with one issue per phase: [#2](https://github.com/ajaymuppuri/metrics-copilot/issues/2) (Phase 0), [#3](https://github.com/ajaymuppuri/metrics-copilot/issues/3) (Phase 1), [#4](https://github.com/ajaymuppuri/metrics-copilot/issues/4) (Phase 2), [#5](https://github.com/ajaymuppuri/metrics-copilot/issues/5) (Phase 3), [#6](https://github.com/ajaymuppuri/metrics-copilot/issues/6) (Phase 4). The plan is in [`docs/plan.md`](docs/plan.md).

## How this repo relates to metrics-platform

- metrics-platform owns the data, the dbt layers, the 15 certified MetricFlow metrics, the Metrics API and an MCP server with 5 tools. Summary: [`docs/background/metrics-platform-summary.md`](docs/background/metrics-platform-summary.md).
- This repo **builds on** that server and its tools (it calls them or wraps them). It **does not edit** metrics-platform. If a change needs metrics-platform to change (a new metric, a column description, a new dimension), write it up as an issue for that repo instead of patching around it here.
- metrics-platform's rules (layers, the single lake writer, pinned versions) still apply to anything this repo reads from it. This repo only **reads** the lake; it never writes to it.

## Non-negotiable rules for the copilot's behaviour

These are product rules. The MCP server must enforce them in code, not only in prompts or tool descriptions, and evals must test them.

1. **Never invent a metric.** Only the certified metrics in metrics-platform exist. A question about MRR, churn or anything else not in the list is refused or redirected, never computed ad hoc. ([ADR-0004](docs/decisions/0004-never-invent-metrics.md))
2. **SQL only on `core_metrics`.** The SQL fallback is for non-metric questions and may read only `core_metrics.revenue_events`, `core_metrics.daily_revenue` and `core_metrics.experiment_visitors`, read-only. Its answers are labelled *uncertified*. A certified metric is always preferred when one fits. ([ADR-0005](docs/decisions/0005-sql-scope-core-metrics.md))
3. **Always cite the source**: the certified metric, or the table the SQL read. ([ADR-0003](docs/decisions/0003-ambiguity-and-citation.md))
4. **Ask back only when the readings change the numbers.** If two readings of a question give meaningfully different numbers, ask. Otherwise answer and state the assumption. ([ADR-0003](docs/decisions/0003-ambiguity-and-citation.md))

## Where the docs live

| Path | What it holds |
|---|---|
| [`docs/README.md`](docs/README.md) | Map of the docs |
| [`docs/plan.md`](docs/plan.md) | Phases, what each delivers, and status |
| [`docs/decisions/`](docs/decisions/) | One ADR per decision, with the alternatives considered. Index: [`docs/decisions/README.md`](docs/decisions/README.md) |
| [`docs/background/`](docs/background/) | Where the ideas came from: podcast notes, the metrics-platform summary |

## Decisions and docs move with the work

- **Record every new decision as an ADR** in `docs/decisions/`: copy the format of an existing one (Status, Date, Context, Decision, Alternatives considered, Consequences), give it the next number, and add it to the index. Include the alternatives that were discussed and why they lost: that is the part future agents can't reconstruct.
- **Don't rewrite an accepted ADR to change the decision.** Write a new ADR that supersedes it, and set the old one's status to `Superseded by ADR-NNNN`. Fixing typos or links is fine.
- **Keep the docs current in the same PR as the change.** If a change alters the plan, update `docs/plan.md`; if it changes how this repo uses metrics-platform, update the summary; if it adds a folder, update `docs/README.md` and this file.
- Before building something, check `docs/plan.md`: if it belongs to a later phase, say so instead of building it early.

## Evals

- Golden evals are drafted by Claude and **reviewed by Ajay one by one** before they count. Mark unreviewed evals as drafts. ([ADR-0009](docs/decisions/0009-eval-authoring.md))
- Expected answers are worked out from metrics-platform's verified numbers, never from the output of the system being graded.
- Grading has no blended score: correctness is a pass/fail gate, safety is a hard gate, citation and ask-back are scored 0-1 by a judge, efficiency is compared among passing answers only. ([ADR-0010](docs/decisions/0010-grading.md))
- Any change to context, tools or prompts gets an eval run, compared with the last recorded run.

## Git

- Work on a branch and open a pull request; don't commit to `main`.
- One topic per PR. The description says what changed, how it was tested, and what wasn't tested.
- Don't push or open PRs unless the user asks.
