# Decision records

One file per decision: context, the decision, the alternatives considered, and consequences. ADRs 0001 to 0011 were made on 2026-12-21 while locking the design. New decisions get the next number; a changed decision gets a new ADR that supersedes the old one (see [AGENTS.md](../../AGENTS.md)). A *Proposed* ADR is an idea under discussion, not a decision to build on.

| ADR | Decision | Status |
|---|---|---|
| [0001](0001-domain-metrics-platform-data.md) | Build on metrics-platform's SaaS billing and experiment data | Accepted |
| [0002](0002-users-business-teams.md) | Users are non-technical business teams | Accepted |
| [0003](0003-ambiguity-and-citation.md) | Ask back only when it changes the numbers; always cite the source | Accepted, refined by ADR-0015 |
| [0004](0004-never-invent-metrics.md) | Never invent a metric outside the certified list | Accepted; for SQL partly enforced, see 0033 |
| [0005](0005-sql-scope-core-metrics.md) | The SQL fallback reads only `core_metrics` | Accepted |
| [0006](0006-interface-claude-plus-mcp.md) | Claude is the chat UI; this repo ships an MCP server | Accepted; the harness's API calls replaced by 0023 |
| [0007](0007-model-choice.md) | Users pick the model; evals compare Sonnet and Haiku | Accepted |
| [0008](0008-knowledge-graph.md) | A lightweight knowledge graph in DuckDB | Accepted |
| [0009](0009-eval-authoring.md) | Claude drafts evals; Ajay reviews each one | Accepted; expected answers replaced by 0017 |
| [0010](0010-grading.md) | Grade with gates, not a blended score | Accepted; correctness check replaced by 0017; missing source added by 0022 |
| [0011](0011-pace-and-phasing.md) | Small phases that each end usable | Accepted |
| [0012](0012-build-with-agents-harness.md) | Build the epic's issues with the agents-harness plugin | Accepted; unchanged workflow copy replaced by 0019 |
| [0013](0013-git-workflow-like-metrics-platform.md) | Set up git and CI the way metrics-platform does | Accepted; unchanged workflow copy replaced by 0019 |
| [0014](0014-conversational-dashboards.md) | Build dashboards by asking for them (future idea) | Proposed |
| [0015](0015-team-aware-definitions.md) | The asker's team picks which definition an ambiguous term means | Accepted; file paths moved by 0016 |
| [0016](0016-deployment-folder-and-eval-sync.md) | One folder per data platform, and a pull request when metrics-platform changes | Accepted; lake build and answer check replaced by 0017 |
| [0017](0017-connect-never-replicate.md) | Connect to metrics-platform's lake, never replicate it; evals hold the query | Accepted |
| [0018](0018-eval-format.md) | One YAML file per eval, checked strictly | Accepted |
| [0019](0019-reviews-as-reviewer-bot.md) | Post agents' reviews as ajay-reviewer-bot, through a workflow | Accepted; replies added by 0020 |
| [0020](0020-replies-as-reviewer-bot.md) | Post agents' replies to review comments as ajay-reviewer-bot too | Accepted |
| [0021](0021-comparing-rows-and-metric-names.md) | How grading treats null rows, cut-off results and metric names | Accepted; relaxed by 0025 |
| [0022](0022-no-source-fails.md) | An answer without a source is not a correct answer | Accepted |
| [0023](0023-evals-on-the-plan.md) | The evals run Claude Code on the user's plan, not the API | Accepted |
| [0024](0024-local-agent-memory.md) | Agents share past sessions through a local funes memory | Accepted |
| [0025](0025-splits-and-loose-names.md) | Grading accepts a metric split further, and looser forms of its name | Accepted; relaxed further by 0031 |
| [0026](0026-glossary.md) | A glossary per data platform says what an ambiguous word can mean | Accepted |
| [0027](0027-what-get-context-returns.md) | `get_context` returns short entries, and of a decision record only the lines about the match | Accepted |
| [0028](0028-rules-in-the-server.md) | The copilot's server carries the rules, and gives no number without its graph | Accepted |
| [0029](0029-teams-in-a-question.md) | How a team's name in a question is read | Accepted |
| [0030](0030-data-up-to.md) | Every result with numbers says what day its data goes up to | Accepted |
| [0031](0031-short-names-and-splits-for-a-filter.md) | Grading accepts a queried metric's name without its participle, and a split instead of a filter | Accepted |
| [0032](0032-definitions-with-the-numbers.md) | Every certified result comes with its metrics' definitions | Accepted |
| [0033](0033-sql-tool-rules.md) | The SQL tool may add up and average, but not count distinct values | Accepted |
| [0034](0034-grading-sql.md) | An SQL answer is graded by its rows, and has to say that it is uncertified | Accepted |
| [0035](0035-query-log.md) | Each query behind an answer gets a line in a local file | Accepted |
| [0036](0036-checks-on-results.md) | Every result is checked for what it doesn't cover, and Claude has to say it | Accepted |
| [0037](0037-hold-back-on-a-failed-check.md) | A number is held back when a data check failed for a table behind it | Accepted |
| [0038](0038-more-rows-than-needed.md) | An SQL query may fetch more rows than the answer needs, and every figure from SQL needs the label | Accepted |
| [0039](0039-focused-agents-in-claude-code.md) | Test focused agents in Claude Code against today's single one, and record what each question uses | Accepted |
| [0040](0040-linking-product-to-revenue.md) | Link product use to revenue, so Claude can look for why a number moved | Accepted |
| [0041](0041-grading-investigations.md) | An investigation is graded on all its queries, and may not call a cause proven | Accepted |
| [0042](0042-history-from-july-with-messy-data.md) | Test data from July 2026, with problems whose true answer is known | Accepted |
| [0043](0043-missing-days-and-changed-counts.md) | Warn about missing days and changed counts, and answer ARR without opening its table | Accepted |
| [0044](0044-compare-models-and-context.md) | Compare several runs at once, and leave pieces of context out for a run | Accepted |
| [0045](0045-own-web-page.md) | A web page on Ajay's own computer | Accepted |
| [0046](0046-look-into-missing-rows.md) | Look into missing rows without being asked, and learn new checks from follow-up questions | Accepted |
| [0047](0047-fast-tests.md) | Tests run in parallel, have a time limit, and can run without a lake | Accepted |
