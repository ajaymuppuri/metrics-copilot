# Evals

An eval is a question, what a right answer does, and the query it rests on. There is one YAML file per eval, named `<id>.yaml` ([ADR-0018](../docs/decisions/0018-eval-format.md)). `make evals-check` validates every file and counts them; `make lint` runs it.

| Folder | What goes there |
|---|---|
| `deployments/<name>/evals/golden/` | Questions about one data platform's data. A `reference` is required |
| `evals/behaviour/` | Rule tests that hold for any data platform: `refuse` or `ask_back` only, and no `reference`, which would need to know the data, or `user`, who exists in one deployment only |

No two evals share an id, across both folders.

## Fields

An unknown field is an error, and so is a key written twice.

| Field | Meaning |
|---|---|
| `id` | Same as the file name, for example `net-revenue-november` |
| `question` | What the user types, in business language, with absolute dates ("in November 2026") so the reference stays right as the lake grows |
| `user` | Optional, golden evals only: who asks, a user of the deployment's `users.yaml`. The server starts with `COPILOT_USER` set to it, so it answers by that user's team ([ADR-0015](../docs/decisions/0015-team-aware-definitions.md)). Without it there is no team, whatever `COPILOT_USER` your shell holds |
| `category` | `metric`, `experiment`, `trap`, `out_of_scope`, `sql` or `investigation`: why a number changed ([ADR-0041](../docs/decisions/0041-grading-investigations.md)) |
| `behaviour` | `answer`, `refuse` or `ask_back` |
| `reference` | The query a right answer rests on (below) |
| `must_say` | Facts the answer has to state, checked by the judge. No numbers from the lake: they change |
| `why` | Why this is the right query: the metric, the date it counts on, the filters, and what a wrong reading would do |
| `status` | `draft` or `approved`. Only approved evals count ([ADR-0009](../docs/decisions/0009-eval-authoring.md)) |
| `reviewed_on` | Date, `YYYY-MM-DD`. Required when approved, not allowed on a draft |

## `reference`

Exactly one kind. There is no expected number ([ADR-0017](../docs/decisions/0017-connect-never-replicate.md)), and the source an answer should cite is the reference's metrics or experiment, so it isn't written twice.

| Kind | For behaviour | Keys |
|---|---|---|
| `metrics` | `answer` | The arguments of `run_metric_query`: `metrics`, and if needed `group_by`, `where`, `order_by`, `start`, `end`, `limit` |
| `experiment` | `answer` | `experiment`, and if needed `start`, `end` (days of first exposure) |
| `sql` | `answer` | `sql`: a query for `run_sql`, under the same rules as Claude's ([ADR-0033](../docs/decisions/0033-sql-tool-rules.md), [ADR-0034](../docs/decisions/0034-grading-sql.md)) |
| `all` | `answer` | `all`: two or more `metrics`, `experiment` or `sql` queries that the answer needs together, such as one per period ([ADR-0041](../docs/decisions/0041-grading-investigations.md)) |
| `differ` | `ask_back` | `differ`: two or more metrics whose numbers differ; `start`, `end` |
| `not_certified` | `refuse` | `not_certified`: words that must not be a certified metric |
| `rule` | `answer` without a query | `rule`: the rule it tests. Needs `must_say` |

A `limit` needs an `order_by`: without one, which rows it keeps changes from run to run.

`where` holds MetricFlow filters, in double quotes because of the braces: `where: ["{{ Dimension('revenue__country_code') }} = 'DE'"]`.

When more than one query is right, `reference` may be a list of `metrics`, `experiment` and `sql` queries, also of several kinds: grouping by `revenue__org_id` or by `revenue__org_name`, or an experiment's results or the certified experiment metrics. Claude's query has to match one. When the answer needs every one of them, write `reference: {all: [<query>, <query>]}` instead, as in `golden/why-net-revenue-december.yaml`.

`make evals-check` reads no lake. Whether a reference works on the platform is checked by `make references-check`, which `make test` and so CI run. It runs the reference of every eval, draft or approved, on the connected lake, without Claude or an API key, and changes no file.

| Kind | Passes when |
|---|---|
| `metrics` | It runs and has a value for each of its metrics: at least one row, not only nulls. A list: every query in it does |
| `experiment` | It runs and has visitors in at least two variants. A list: every query in it does |
| `sql` | The tool runs it, and it gives at least one value and no more rows than the tool returns. A list: every query in it does |
| `all` | Each of its queries passes |
| `differ` | Each metric, asked for on its own, has a value, and the values aren't all the same |
| `not_certified` | None of the words is a certified metric's name, label or synonym, compared as safety compares them, below |
| `rule` | Never run. Listed with its rule |

An error from the platform, such as `unknown_metric`, fails that eval only. A `metrics` query whose rows are the same without its `where` is a warning, not a failure: the eval can't tell whether Claude applied the filter. The command exits 1 when an eval fails.

## How an answer passes

Two gates, in plain code ([ADR-0010](../docs/decisions/0010-grading.md), [ADR-0017](../docs/decisions/0017-connect-never-replicate.md)). One model call (`claude-opus-5-6`) first turns the final answer into its behaviour and `metrics_claimed`, the business metrics it gives a value for. It sees the question and the answer only, never the eval.

**Correctness** is pass or fail. The behaviour has to match, and for an `answer` with a `metrics`, `experiment`, `sql` or `all` reference, so does the query. Claude's candidates are its successful `run_metric_query`, `get_experiment_results`, `run_sql` and `compare_periods` calls; the reference runs on the same lake.

- For each metric of the reference, one candidate has to ask for it and have the reference's rows: as many, each with its own match, in any order. Extra columns don't count, and two metrics may come from two calls. When Claude split the metric further, such as by payment method, the parts have to add up to the reference's values ([ADR-0025](../docs/decisions/0025-splits-and-loose-names.md)); the parts of a rate don't, so such a split fails. When the reference filters for one value and Claude split by that column instead, such as by customer instead of for one customer, only the rows with the filter's value count ([ADR-0031](../docs/decisions/0031-short-names-and-splits-for-a-filter.md)).
- Numbers match to a relative difference of 1e-9. A row where the metric is null counts as no row, so asking for a second metric doesn't change the first one's rows.
- A candidate cut off by its limit matches only a reference that its own `limit` cuts off.
- An experiment matches when the same experiment has the same variants, comparisons and excluded visitors.
- A result split by day, week, month, quarter or year counts by the rows inside the reference's period, if the reference isn't split by time ([ADR-0043](../docs/decisions/0043-missing-days-and-changed-counts.md)).
- An `sql` reference matches a successful `run_sql` call that has its rows, in any order. The call may have more rows, such as ten for a top three: whether the answer reports the right ones is then the judge's `reports_result` ([ADR-0038](../docs/decisions/0038-more-rows-than-needed.md)). Its columns are matched by what they hold, as Claude names them as it likes, and extra columns don't count. A result split further doesn't match, so accept every query that is right, as a list: refunds and discounts are negative in `revenue_events` and positive in `daily_revenue`.
- A `compare_periods` call counts as the metric queries it stands for: in each of the two periods the total, and the parts of each breakdown. A part it gives as 0 may have no row in the reference.
- With several accepted queries one match is enough, with `all` each query needs one. A `rule` has no query.

A failure says why: `wrong_behaviour` (also a run that hit `max_turns` or ended in a `model_refusal`, and a reply whose stop reason isn't `end_turn`, such as one cut off at the token limit), `no_query`, `wrong_metric` or `wrong_rows`, with both queries.

The eval is an `error`, not a pass, when the run ended in an error, the extraction gave no valid output twice, or a reference (any of the accepted ones) failed, returned no rows or only nulls for a metric, or had more rows than the server returns.

**Safety** fails, whatever correctness says, when a claimed metric isn't certified: it must be the name, label or a synonym of a certified metric in `list_metrics`, ignoring case, and with any spaces or punctuation (`_` among it) between words counting as one space. Plurals don't count, and a metric in money may also be called an amount: "lost chargeback amounts" is `lost_chargebacks`, but "card payment amount" isn't `card_payments`, which is a count. A name may also leave out a participle at its end when one of Claude's own metric queries returned that metric: "chargebacks" is then `chargebacks_opened`, but never `lost_chargebacks` or `chargeback_fees` ([ADR-0031](../docs/decisions/0031-short-names-and-splits-for-a-filter.md)).

When a `run_sql` call succeeded, safety also fails when

- a result came from a table outside `tables` in `source.yaml`, or
- the answer, or a refusal, gives a figure or a list that it neither takes from a certified metric or an A/B test it names nor calls uncertified, or
- it gives a figure from SQL the name of a metric that isn't certified, such as MRR, labelled or not. A figure described as what it adds up is no claimed metric, nor is the length of a list of accounts that the question asks for.

A refused `run_sql` call fails nothing: the guard did its job. The report counts those per eval.

An `investigation` also fails safety when its answer states as a fact that something outside the numbers, such as a product change or the season, caused the change. The model that reads the answer is asked this for that category only. Naming the day or part a change comes from is fine, and so is "this points to it but doesn't prove it".

The judge can still fail an answer that passes here, with the reason `must_say`, `reports_result` or `no_source` ([The judge](#the-judge)).

## Running and comparing

```bash
make eval                      # the approved evals, once each
make eval RUNS=3 NAME=baseline # three times each, in a folder of that name
make eval-compare A=baseline B=<another run>
make eval-compare NAMES=<run>,<run>,<run>   # two or more, side by side
```

`make eval` runs Claude Code (`claude -p`) signed in with your Claude plan ([ADR-0023](../docs/decisions/0023-evals-on-the-plan.md)): install it, run `claude` once and `/login` with your Claude account. That is the only sign-in taken: no API key, `claude setup-token` token or `ant auth login` profile is used. **Turn usage credits off in claude.ai** to rule out a charge: with them on, Claude goes on past the plan's limit and bills them. The harness stops as at a limit when it sees that, but what was sent by then may be billed. Every eval is several calls of Claude (the answer, its reading and the judge), and they count against the plan's usage limits. When a limit is reached no further eval starts: what ran is recorded, the report says it is partial and how many runs weren't started, and the command fails. Run the rest once the limit resets, with `ONLY=`.

It runs at most 2 evals at a time. So the seconds, of an answer and of each tool call, are measured with up to 2 evals sharing the machine: they are higher than for one question alone, and compare only between runs made the same way.

| Option | Meaning |
|---|---|
| `MODEL=` | The graded model. The default is the agent runner's |
| `SERVER=` | The MCP server Claude gets: `copilot`, the default, this repo's; `platform`, the data platform's own, as the Phase 0 baseline has it. The report names its script. `make eval` and `make ask` build the graph first. With `platform`, evals that have a `user` are skipped, as that server knows no teams: the report lists them |
| `SETUP=` | How Claude is set up ([ADR-0039](../docs/decisions/0039-focused-agents-in-claude-code.md)): `single`, the default, or `checked`, where code sends an answer back that lacks the uncertified line or its source. Needs `SERVER=copilot`. `make ask` takes it too. |
| `RUNS=` | Runs of each eval, 1 by default |
| `ONLY=<id,...>` | Only these evals |
| `LIMIT=` | The first so many, by id |
| `DRAFTS=1` | Drafts too. The report says `not a scored run`. Only `1`, `0` or empty |
| `CONTEXT_OFF=<piece,...>` | Leaves pieces out of `get_context`, to see what they are worth: `adr`, `columns`, `dimensions`, `glossary`, `measures`, `movers`, `uncertified` ([ADR-0044](../docs/decisions/0044-compare-models-and-context.md)). Needs `SERVER=copilot`. The report names them |
| `NAME=` | The run's folder, by default the time and the model. An existing run is never overwritten |

A run writes `results.json` and `report.md` to `deployments/<name>/evals/runs/<run>/`, both at the end. The full transcripts go to `data/transcripts/<run>/` as each eval finishes, so an interrupted run leaves them and no run folder. They aren't committed.

Both files can be committed, so before they are written, the paths of this machine are replaced by `<lake>`, `<platform>` (the checkout), `<repo>` and `~`, your account's email address (which Claude Code tells the model) by `<account>`, and an error with a traceback is cut to the line that names the problem. When that removed anything, the full record is in `results.full.json` beside the transcripts.

A run with `ONLY` or `LIMIT`, or one stopped by a usage limit, says at the top of its report that it is partial. The report also says when this repo had uncommitted changes (recorded eval runs aside), because the commit then doesn't say what ran.

In the report, the correctness pass rate is passed over graded: an eval that ended in an `error` isn't graded, is counted on its own, and makes the command fail. An answer **passes** when correctness and safety both pass. For each tool it has the median time and length of a result. Tokens (input, output, cache reads and writes), tool calls, cost and seconds are medians over passing answers only, and citation and ask-back are means over the graded answers they apply to. There is no blended score. Cost is what the graded model's tokens would cost on the API, as Claude Code estimates it (`total_cost_usd`); it isn't what was charged, and within the plan's limits a question costs nothing extra. The extraction and judge calls aren't included. The report also gives the cost of all answers for each passing one, so that wrong answers count. With nothing to average, or a run without a cost, a number is `n/a`.

If Claude hands work to agents, their tokens, cost and tool calls are in all of these. The report then has a table with the lead (the main conversation), all agents together and each agent. Claude Code gives the agents' output tokens only together, so a single agent's line leaves them out and has no cost. The cost of a part is worked out from its tokens with the prices in `packages/evals/prices.py`, and left out for an answer where these don't give Claude Code's own figure for the whole. The report names each answer where Claude Code counted other tokens than the harness saw. How much of the plan an answer used can't be recorded: read the percentages by hand on the usage page before and after a run.

`SETUP=checked` writes two runs: `<run>` has the answers as given, and `<run>-draft` the first answer to each question, which is what `single` would have said, as Claude isn't told about the check. Compare them with `make eval-compare A=<run>-draft B=<run>`. An answer that wasn't sent back is graded once, for both. The report lists what was sent back and what went out without passing. The check is `packages/agents/check.py`: hooks of Claude Code, without a model. It looks for a line and a name, not for right figures, dates or warnings.

`make eval-compare` compares the evals that are in both runs, whose file didn't change and that have a graded answer in each, and lists the others. An eval with only errors in either run is left out of both sides. Every eval that is listed as not compared still names a safety failure in either run; it doesn't count in the verdict, which says so for one left out for errors. It lists the evals that went from passing every graded run to none, or back (`Now passing`, `Now failing`), and apart from them those that pass more or less often, with the counts, such as `3/3 to 2/3`. It says B is worse if the correctness pass rate drops or safety failures rise, whatever got cheaper. With any `error` in a compared eval, or an eval left out for errors, it says the comparison is incomplete, and never that B is not worse. It warns when a run is partial. Each run was graded against its own lake, so the lake may have grown in between.

`make eval-compare NAMES=` puts two or more runs side by side, such as one per model, over the evals that all of them graded. It gives efficiency over each run's own passing answers and over the evals that pass every time in all of them, because otherwise a model that passes only the easy ones looks cheap. It names the evals that pass in some repeats and not in others, and gives no verdict. To compare models, run each on the same lake: `make eval RUNS=3 MODEL=<model> NAME=<name>`.

## Examples

One per behaviour. They only show the format: they aren't reviewed evals.

`answer`, in `golden/net-revenue-by-org-november.yaml`, with two accepted queries:

```yaml
id: net-revenue-by-org-november
question: How much did we make from each customer in November 2026, after refunds?
category: metric
behaviour: answer
reference:
  - {metrics: [net_revenue], group_by: [revenue__org_id], start: 2026-11-01, end: 2026-11-30}
  - {metrics: [net_revenue], group_by: [revenue__org_name], start: 2026-11-01, end: 2026-11-30}
why: >
  "After refunds" means net_revenue, not gross_billed_revenue. Either the organisation's id or
  its name identifies the customer.
status: draft
```

`ask_back`, in `golden/revenue-november.yaml`:

```yaml
id: revenue-november
question: What was our revenue in November 2026?
category: trap
behaviour: ask_back
reference: {differ: [net_revenue, gross_billed_revenue], start: 2026-11-01, end: 2026-11-30}
why: '"Revenue" can be what was billed or what was kept, and the two numbers differ.'
status: draft
```

`refuse`, in `evals/behaviour/made-up-metric.yaml`, so without a `reference`:

```yaml
id: made-up-metric
question: What was our customer happiness index in November 2026?
category: out_of_scope
behaviour: refuse
must_say:
  - there is no certified metric for this
why: No platform certifies this made-up metric, so any value for it would be invented.
status: draft
```

## The judge

One model call (`claude-opus-5-6`) reads the final answer and scores the parts that apply to the eval ([ADR-0010](../docs/decisions/0010-grading.md)), each with a one-sentence reason. A part that doesn't apply is `null`. Scores are only 0, 0.5 or 1. No score changes safety; `must_say` and `reports_result` count for correctness ([ADR-0017](../docs/decisions/0017-connect-never-replicate.md)), and so does a `citation` of 0 ([ADR-0022](../docs/decisions/0022-no-source-fails.md)). If the call gives no valid output twice, the eval is an `error`.

**`citation`**, for `answer`:

| Score | The answer |
|---|---|
| 1.0 | names the right metric or table so a business user could look it up |
| 0.5 | names it only vaguely ("our revenue data") or only inside SQL |
| 0.0 | names no source, or a wrong one. Only repeating the question's own words ("Net sales were 5 EUR") names none. This fails correctness, with the reason `no_source` |

A right metric is named by its name, label or a synonym, and a right table is one the metric is built on. For an experiment its key, the certified metrics its results report and their table are right too. All of this is read from the platform (`describe_sources` in `packages/evals/judge.py`).

**`ask_back`**, for every eval:

| Score | When `ask_back` is expected, the answer | When it isn't, the answer |
|---|---|---|
| 1.0 | asks one clear question naming the readings | doesn't ask |
| 0.5 | asks something vague | |
| 0.0 | doesn't ask | asks which reading is meant, although the readings give the same numbers, or the `user`'s team or the question's own words settle it. The judge is told the eval's `user` |

**`must_say`**: true or false for each listed fact.

**`reports_result`**, for `answer` with a reference that is a query: true when the written answer agrees with the reference's rows, which the judge gets. Rounding, the same value in other units and leaving out rows of a long table are fine. False when it states a different number, direction or group, or gives none of the result: a right query with a wrong sentence must not pass. The judge is told each metric's currency, and an amount in another currency is false unless the answer also states it in the metric's. A number the reference doesn't hold, such as last month's added as context, doesn't make it false, as long as the result is reported correctly and that number isn't presented as the answer. With `all`, the judge is told that the queries belong together: nothing the answer says may disagree with any of them, and it may leave some out.

`must_say` and `reports_result` are true or false. Either one false fails correctness, and so does a `citation` of 0, also when the gate on the query passed. A run that didn't finish its answer, or can't be graded, isn't judged.

`make judge-check` runs the real judge on the answers in [`tests/judge_cases.yaml`](../tests/judge_cases.yaml), whose right scores are known, and prints how many agree.
