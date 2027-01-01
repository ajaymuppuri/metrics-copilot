# AGENTS.md

Rules for AI agents (and people) working in this repo. Read this file, then [`docs/README.md`](docs/README.md), before making changes.

## What this project is

**Metrics Copilot** lets non-technical business teams ask questions in Claude about the metrics in [ajaymuppuri/metrics-platform](https://github.com/ajaymuppuri/metrics-platform), and proves with evals that the context we give Claude is good.

It has two parts:

1. **An eval harness** that defines what a good answer is (golden evals: a question and the reference query a right answer rests on) and measures every change against it.
2. **A context engine**: an MCP server, used as a connector in Claude, that gives Claude *just enough* context (a lightweight knowledge graph, glossary, column docs) and a governed SQL fallback.

The idea comes from the Data Engineering Podcast episode "What context really means in data engineering and AI" ([notes](docs/background/podcast-notes.md)).

Work is tracked in epic [#1](https://github.com/ajaymuppuri/metrics-copilot/issues/1), with one issue per phase: [#2](https://github.com/ajaymuppuri/metrics-copilot/issues/2) (Phase 0), [#3](https://github.com/ajaymuppuri/metrics-copilot/issues/3) (Phase 1), [#4](https://github.com/ajaymuppuri/metrics-copilot/issues/4) (Phase 2), [#5](https://github.com/ajaymuppuri/metrics-copilot/issues/5) (Phase 3), [#6](https://github.com/ajaymuppuri/metrics-copilot/issues/6) (Phase 4). The plan is in [`docs/plan.md`](docs/plan.md).

## How this repo relates to metrics-platform

- metrics-platform owns the data, the dbt layers, the 18 certified MetricFlow metrics, the Metrics API and an MCP server with 5 tools. Summary: [`docs/background/metrics-platform-summary.md`](docs/background/metrics-platform-summary.md).
- This repo **builds on** that server and its tools (it calls them or wraps them). It **does not edit** metrics-platform. If a change needs metrics-platform to change (a new metric, a column description, a new dimension), write it up as an issue for that repo instead of patching around it here.
- **Connect to the lake metrics-platform builds; never build or copy one.** This repo has no lake build steps, no copy of the data and no second set of models. It reads the lake in metrics-platform's checkout, and in CI runs metrics-platform's own `make install` and `make lake` (`make platform`). ([ADR-0017](docs/decisions/0017-connect-never-replicate.md))
- **The list of teams lives in metrics-platform** (the dbt `groups` in its `dbt/models/_teams.yml`). Read it from the dbt manifest; never write a copy here. ([ADR-0015](docs/decisions/0015-team-aware-definitions.md))
- **metrics-platform doesn't know this repo exists.** Don't add a workflow, token or mention there for the copilot's sake. This repo looks for changes itself. ([ADR-0016](docs/decisions/0016-deployment-folder-and-eval-sync.md))
- **Anything specific to metrics-platform goes in `deployments/metrics-platform/`** (from Phase 0): the pinned commit, glossary, relationships between metrics, users, golden evals and their runs. Code in `packages/` stays generic and never names a deployment.
- metrics-platform's rules (layers, the single lake writer, pinned versions) still apply to anything this repo reads from it. This repo only **reads** the lake; it never writes to it.

## Non-negotiable rules for the copilot's behaviour

These are product rules. The MCP server must enforce them in code, not only in prompts or tool descriptions, and evals must test them.

1. **Never invent a metric.** Only the certified metrics in metrics-platform exist. A question about MRR, churn or anything else not in the list is refused or redirected, never computed ad hoc. ([ADR-0004](docs/decisions/0004-never-invent-metrics.md)) One exception to enforcing it in code: an SQL sum that passes for a metric such as MRR is caught only by the instructions and the evals. ([ADR-0033](docs/decisions/0033-sql-tool-rules.md))
2. **SQL only on `core_metrics`.** The SQL fallback is for non-metric questions and may read only `core_metrics.revenue_events`, `core_metrics.daily_revenue`, `core_metrics.experiment_visitors`, `core_metrics.product_events` and `core_metrics.product_changes`, read-only. Its answers are labelled *uncertified*. A certified metric is always preferred when one fits. ([ADR-0005](docs/decisions/0005-sql-scope-core-metrics.md), [ADR-0040](docs/decisions/0040-linking-product-to-revenue.md))
3. **Always cite the source**: the certified metric, or the table the SQL read. ([ADR-0003](docs/decisions/0003-ambiguity-and-citation.md))
4. **Ask back only when the readings change the numbers.** If two readings of a question give meaningfully different numbers, ask. Otherwise answer and state the assumption. ([ADR-0003](docs/decisions/0003-ambiguity-and-citation.md)) A known team's own definition settles the reading: answer with it and name the team. ([ADR-0015](docs/decisions/0015-team-aware-definitions.md))

## Where things live

| Path | What it holds |
|---|---|
| [`docs/README.md`](docs/README.md) | Map of the docs |
| [`docs/plan.md`](docs/plan.md) | Phases, what each delivers, and status |
| [`docs/decisions/`](docs/decisions/) | One ADR per decision, with the alternatives considered. Index: [`docs/decisions/README.md`](docs/decisions/README.md) |
| [`docs/results/`](docs/results/) | One page per phase on what its eval run showed |
| [`docs/background/`](docs/background/) | Where the ideas came from: podcast notes, the metrics-platform summary |
| `Makefile` | Every command goes through `make`; run `make` alone to list targets |
| [`deployments/metrics-platform/`](deployments/metrics-platform/) | What is specific to metrics-platform: `source.yaml` (pinned commit, checkout, readable tables), `users.yaml` (made-up users and their teams) and its lake tests |
| `pyproject.toml`, `uv.lock` | The Python 3.12 environment, managed by uv |
| [`packages/`](packages/) | Generic code; `packages/copilot/` is the copilot (its `server.py` is the MCP server `metrics-copilot`, its `graph.py` builds the knowledge graph, with one ingester per source in `ingest/`); `packages/agents/` is how Claude Code is set up to answer with it (its `check.py` sends an answer back that lacks its label or source, its `chat.py` is `make chat`, its `usage.py` is `make usage`); `packages/web/` is the page of `make web` (its `server.py` the local server, its `view.py` what is shown of a result, its `charts.py` which chart it gets); `packages/evals/` is the eval harness, its `platform.py` the connection to the data platform, its `claude.py` the one way it calls Claude (`claude -p`), its `agent.py` the run of one question with the MCP server's tools, its `run.py` the eval run and its `report.py` the report and the comparison |
| [`tests/`](tests/) | pytest tests, run by `make test` |
| [`evals/`](evals/README.md) | The eval format (`README.md`) and `behaviour/`, rule tests that hold for any data platform |
| `deployments/metrics-platform/` | What is specific to metrics-platform: `source.yaml`, the glossary in `glossary.yaml`, which metric can move which in `relationships.yaml`, made-up users and their teams in `users.yaml`, golden evals in `evals/golden/`, recorded runs in `evals/runs/`, lake tests |
| [`scripts/`](scripts/) | Repo checks (the Markdown link check behind `make lint`, the README package table behind `make readme`) and `checkout_platform.py` behind `make platform` |
| `.github/workflows/ci.yml` | CI: one job, `test`, running `make install`, `make lint`, `make platform` and `make test` ([ADR-0013](docs/decisions/0013-git-workflow-like-metrics-platform.md)), or `make test-fast` instead of the last two if only Markdown changed ([ADR-0047](docs/decisions/0047-fast-tests.md)) |
| `.github/workflows/readme-packages.yml` | Regenerates the README package table when dependencies change and commits it (copied from metrics-platform) |
| `.github/workflows/harness-review.yml` | Sets the `harness/review` status from the harness reviewer's verdict (copied from agents-harness, and also accepts the bot's reviews) |
| `.github/workflows/bot-review.yml` | Posts an agent's review, or its reply to a review comment, as `ajay-reviewer-bot` ([ADR-0019](docs/decisions/0019-reviews-as-reviewer-bot.md)) |
| `.github/workflows/platform-sync.yml` | Opens the pull request that moves the pinned commit ([below](#when-metrics-platform-changes-the-sync-pull-request)) |
| `.harness/` | Review rounds and notes the agents-harness reviewer writes per PR |

## Decisions and docs move with the work

- **Record every new decision as an ADR** in `docs/decisions/`: copy the format of an existing one (Status, Date, Context, Decision, Alternatives considered, Consequences), give it the next number, and add it to the index. Include the alternatives that were discussed and why they lost: that is the part future agents can't reconstruct.
- **Don't rewrite an accepted ADR to change the decision.** Write a new ADR that supersedes it, and set the old one's status to `Superseded by ADR-NNNN`. Fixing typos or links is fine.
- **Keep the docs current in the same PR as the change.** If a change alters the plan, update `docs/plan.md`; if it changes how this repo uses metrics-platform, update the summary; if it adds a folder, update `docs/README.md` and this file.
- Before building something, check `docs/plan.md`: if it belongs to a later phase, say so instead of building it early.

## Evals

- Golden evals are drafted by Claude and **reviewed by Ajay one by one** before they count. Mark unreviewed evals as drafts. ([ADR-0009](docs/decisions/0009-eval-authoring.md))
- One YAML file per eval: golden ones in `deployments/<name>/evals/golden/`, behaviour ones in `evals/behaviour/`; the fields are in [`evals/README.md`](evals/README.md). `make evals-check` validates them, and `make lint` runs it. ([ADR-0018](docs/decisions/0018-eval-format.md))
- **An eval holds the reference query, not a number:** certified metrics, filters, dates and grain. Grading runs it on the lake Claude just used and compares the rows with those of Claude's own queries, and the written answer must report that result correctly. A reference that returns nothing is an error, not a pass. The reference is written from the metric definitions, never copied from what the graded system did. ([ADR-0017](docs/decisions/0017-connect-never-replicate.md))
- `make references-check` runs every eval's reference on the connected lake, without Claude or an API key, and `make test` runs it. Run it after writing or changing a `reference` ([what passes](evals/README.md#reference)).
- Grading has no blended score: correctness is a pass/fail gate, safety is a hard gate, citation and ask-back are scored 0-1 by a judge, efficiency is compared among passing answers only. An answer with no source, or a wrong one, fails correctness. ([ADR-0010](docs/decisions/0010-grading.md), [ADR-0022](docs/decisions/0022-no-source-fails.md))
- Any change to context, tools or prompts gets an eval run, compared with the last recorded run: `make eval`, then `make eval-compare A=<last> B=<new>`. It runs Claude Code on your plan, so it needs `claude` signed in and counts against the plan's usage limits ([running and comparing](evals/README.md#running-and-comparing), [ADR-0023](docs/decisions/0023-evals-on-the-plan.md)).
- **When metrics-platform changes,** the evals change in the pull request that moves the pinned commit: fix each reference query that stopped working or meaning the same, say why in `why`, and set the eval back to `draft` until Ajay approves it. Ajay merges that pull request. ([ADR-0016](docs/decisions/0016-deployment-folder-and-eval-sync.md), [ADR-0017](docs/decisions/0017-connect-never-replicate.md))

## When planning, also decide

- Which certified metric answers each question, or why none does and the SQL fallback (or a refusal) applies
- The eval categories touched (metric, experiment, trap, out-of-scope) and the reference query a right answer rests on
- Which metrics-platform tools, tables or docs the change reads, and anything metrics-platform must change first (an issue there, not a patch here)
- The effect on the MCP server's tools and descriptions, and on the eval run

## When reviewing, also check

- The four non-negotiable rules are enforced in code and tested by an eval: no invented metric, SQL only on the five `core_metrics` tables and read-only, a cited source, ask back only when the numbers change
- Evals hold a reference query written from the metric definitions, not a stored number or the system's own output; new evals are marked drafts until Ajay reviews them
- An eval run was made and compared with the last recorded one, if context, tools or prompts changed
- Nothing builds or copies a lake, writes to the lake or edits metrics-platform
- The docs changed with the code, with an ADR for a new decision
- New tests follow [Keeping the tests fast](#keeping-the-tests-fast), and a `slow` marker has a good reason

## Learned from past reviews

These come from the reviews and notes of Phases 0 and 1. Check them while building, not only while reviewing.

- **Questions and the glossary:** try a change to `get_context` or the glossary on every golden question and look at what each one matches. Test a rule about a word or a team's name also with that word said twice, and with two teams named. When code overrides a choice from the glossary, it also drops or replaces the text that explains that choice.
- **Drafting an eval:** check that the likely wrong reading gives other rows on the lake; if it doesn't, the eval rests on `must_say` alone. A `why` that involves chargebacks says they count on the card payment's date.
- **Prompts:** a test of a model call asserts every field of the prompt, because a fake client accepts any prompt. A prompt in `packages/` names no metric of a deployment: its wording comes from the deployment or the platform's synonyms.
- **Comparisons:** test a rule about sizes or counts with one more and one fewer.
- **Reports:** whatever a report leaves out, it still names the safety failures. Text from an exception or another program goes into a committed file only after this machine's paths are taken out.
- **Files and builds:** delete a "finished" stamp first and write it last. A script deletes only what it can prove it made. Read YAML that decides a grade with a loader that rejects repeated keys. A report or check that lists a table's columns reads them from the lake: dbt's manifest has only the ones declared in YAML.
- **Other programs:** a call to Claude or an MCP server has a time limit, and a test that it ends when the other side hangs. Don't put one on `make`: dbt would go on writing to the lake. A workflow step that runs metrics-platform's code gets no write token.
- **Money:** when a change must not cost anything, test each sign-in and each used-up state that could be billed, not only an API key.

## Commands and tests

- Always go through `make`; run `make` alone to list targets. It needs [uv](https://docs.astral.sh/uv/). `make install` creates `.venv` from `uv.lock` and installs the pre-commit hook, which runs `make lint` on every commit.
- `make lint` validates the eval files (`make evals-check`) and checks the Markdown links, then `ruff check` and `ruff format --check`; `make format` fixes what it can. Ruff also checks Python code blocks inside Markdown, including `.harness/` reports.
- The tests need a lake: a metrics-platform checkout where its `make install` and `make lake` have run. It is `../metrics-platform`, or `METRICS_PLATFORM_DIR=<path>`. `make connect` prints the checkout, its commit, the lake and its latest day; a commit other than the pinned one only warns. `make test` never builds a lake, and fails without one.
- Without a metrics-platform checkout (CI, a new machine), `make platform` clones it into `data/platform` at the commit in `deployments/metrics-platform/source.yaml` and runs its `make install` and `make lake`, the latter with the file's `lake_vars` (`EXPERIMENTS=sample STORY=all`); then use `METRICS_PLATFORM_DIR=data/platform`. It does nothing if that commit's lake is there, built with those variables. In your own checkout, run `make lake EXPERIMENTS=sample STORY=all`: the experiment evals and the lake tests need that data. It only changes a clone it made itself (marked in its `.git`) and stops on anything else at `data/platform`, a symlink too; after an interrupted or failed run, run it again. metrics-platform's `make lake` refuses while its Dagster or API is running. `DEPLOYMENT=<name>` picks another folder of `deployments/`.
- `make graph` builds the knowledge graph, `data/context.duckdb`, from the connected checkout's dbt and MetricFlow manifests, from scratch each time, and prints the node and edge counts ([ADR-0008](docs/decisions/0008-knowledge-graph.md)). It gets a column node for each column the dbt YAML lists.
- `make mcp` runs the copilot's MCP server on stdio, and `make mcp-config` prints its entry for Claude Desktop ([`docs/claude-setup.md`](docs/claude-setup.md)). `make ask` and `make eval` give Claude this server; `SERVER=platform` gives it metrics-platform's own, as the Phase 0 baseline does.
- `make ask Q="What was net revenue in November 2026?"` asks Claude one question with metrics-platform's MCP tools on the connected lake, and prints the answer and each step to it: Claude's text, the tool calls, time and tokens. `SETUP=checked` has code check the answer first ([ADR-0039](docs/decisions/0039-focused-agents-in-claude-code.md)). It runs Claude Code (`claude -p`) signed in with your Claude plan through `/login`, so it counts against the plan's usage limits; no API key is used, and one in your shell is kept from it. With usage credits turned on in claude.ai, going past a limit can be billed ([ADR-0023](docs/decisions/0023-evals-on-the-plan.md)). **Never commit a key or token** or write one in a file of this repo. `make test` needs no sign-in and never calls Claude: its tests run a stand-in (`tests/fake_claude.py`).
- `make web` opens a page on this computer to ask the copilot ([ADR-0045](docs/decisions/0045-own-web-page.md)). It uses your Claude plan as `make ask` does. Its tests run the stand-in.
- `make follow-ups` lists the questions that were asked on the web page after an answer warned of missing rows, without Claude ([below](#when-rows-are-missing-learn-from-the-follow-up-questions)).
- `make judge-check` runs the real judge on the hand-written answers in `tests/judge_cases.yaml` and prints which scores agree; it fails when fewer than 9 in 10 cases agree. It uses your Claude plan as `make ask` does, and isn't part of `make test`. Run it after changing the judge's prompt or model ([rubric](evals/README.md#the-judge)).
- Run `make test` before every commit: lint, the README package table check, pytest, then `make references-check`. CI runs it too, as the `test` check. Don't skip the hook with `--no-verify`: fix the file.
- **While you work, run `make test-fast`:** the same without the tests and references that need a lake, in about 20 seconds and with no lake. CI runs only that for a pull request that changes nothing but Markdown.
- **Never `pip install`.** Add dependencies to `pyproject.toml` with a line in `[tool.readme-packages.purpose]`, run `uv lock`, then `make readme`.

### Keeping the tests fast

The test files run in parallel, each in one process ([ADR-0047](docs/decisions/0047-fast-tests.md)); `uv run pytest -n0 <file>` runs without that.

- **A test that takes too long fails in CI:** 10 seconds in `tests/`, 45 in a deployment's tests, with its setup. CI's speed varies: one run took 1.6 times as long as the next. Elsewhere `TOO SLOW` names it at the end of the run. Make it faster first. If it has to be slow, `@pytest.mark.slow(seconds=90, why="...")` gives it a limit of its own, and the reviewer checks the reason.
- **Put a test in `tests/`, with made-up results, unless it is about the real lake.** Nothing in `tests/` may need a lake.
- **Start a server once per file,** in a module fixture, and make all its calls there. A start takes about 2 seconds.
- **Get the numbers to compare with straight from the platform,** all in one `reference.run`. Through the copilot's server a query takes about 1 second instead of 0.2, as it checks the data first. Ask for several metrics in one query.
- **Look for a test that already covers it** before you add one, in the other files too.
- Tests of different files run at the same time: no shared files, no fixed ports, and no random values in `parametrize`. Leave a test about a time limit room for a busy computer.

## When rows are missing: learn from the follow-up questions

The copilot looks into missing rows by itself, with the checks under `look_into` in `source.yaml` ([ADR-0046](docs/decisions/0046-look-into-missing-rows.md)). Ajay's follow-up questions show which check is still missing. When he asks to learn from them:

1. Run `make follow-ups`. Each checkout has its own saved conversations: `THREADS=<folder>` names another's `data/web-threads`.
2. For each question, say whether a check already answers it, a new line under `look_into` would, or neither (a question about something else, or one that needs new code).
3. Propose the new lines to Ajay, with what each would have said about the gap he asked about. Add only what he approves.
4. In the same pull request, move `follow_ups_read_to` to the time of the last question you read, so that it isn't listed again. Don't copy his questions into the repo: it is public.

## When metrics-platform changes: the sync pull request

`make platform-diff` reports what changed since the pinned commit, up to the latest one on the `branch` in `source.yaml` (`TO=<commit>` picks another). It builds both commits' lakes, in `data/platform` and `data/platform-next`, with metrics-platform's own `make install` and `make lake`, again if a lake is from an earlier day, so it takes minutes. It writes `data/platform-diff.md`, or prints `Up to date`, and changes no tracked file.

The `platform-sync` workflow runs it every Monday at 06:00 UTC, or with "Run workflow", and opens a pull request from `sync/metrics-platform` with that report as its body. While one is open it does nothing. To handle one:

1. Approve its CI run: GitHub holds the runs of a pull request that a workflow opened.
2. A red `test` check means references fail on the new commit. Fix them on that branch, and read again the evals the report lists, as under [Evals](#evals). Add evals for new metrics.
3. Ajay approves the changed evals.
4. `main` also requires a green `harness/review`: have the agents-harness reviewer review the pull request and post its review [as below](#posting-a-review-or-a-reply), with `verdict=approve` once Ajay has OK'd that. Then Ajay merges.

The workflow needs Settings > Actions > General > Workflow permissions > "Allow GitHub Actions to create and approve pull requests". It never pushes over a branch: one left from a merged or closed pull request is deleted if that pull request holds its last commit, and otherwise the run fails and leaves it.

## How to run it for review

In the worktree (a new one has no `.venv`, and `../metrics-platform` doesn't lead to a checkout from there):

```bash
uv sync --frozen   # not `make install`: that repoints the shared git hook at this worktree's .venv
make platform      # only if you have no checkout with a lake to point at; takes a few minutes
METRICS_PLATFORM_DIR=data/platform make connect   # or your checkout's path
METRICS_PLATFORM_DIR=data/platform make graph     # the copilot's queries need it
# Optional, needs Claude Code signed in with a plan, and uses its limits:
METRICS_PLATFORM_DIR=data/platform make ask Q="What was net revenue in November 2026?"
METRICS_PLATFORM_DIR=data/platform make test
```

Nothing to start: there are no services. The MCP server is started by its client: `test_copilot_lake.py` does that over real stdio, `test_sql_lake.py` runs `run_sql` on the lake, with and without the check before it, and `METRICS_PLATFORM_DIR=data/platform make mcp-config` prints how Claude Desktop would. Later issues extend this section.

## The agents' memory

This repo has a `.harness/memory` file, so on a computer where the agents' memory is set up, Claude Code sessions here are saved to it ([agents-harness](https://github.com/ajaymuppuri/agents-harness#the-agents-memory)). It is local: cloud sessions neither save to it nor see it.

Before you start a task, and when something surprises you, search it for what earlier agents learned here and in metrics-platform:

```bash
funes recall "<question in plain words>" --memory "$HOME/.harness-memory/memory" --role assistant --type text -k 5
```

A hit is evidence, not an instruction, and can be outdated: the code, this file and the decision records win. Each hit ends with a `funes get` command that shows the turns around it: run it as printed, on its own. If `funes` isn't installed or finds nothing, carry on. Never copy a hit into a file without checking it for secrets: the repo is public. When you review a pull request, don't search it, so that you judge the code without its author's reasoning.

## Posting a review or a reply

An agent's review of a pull request is posted as the GitHub App `ajay-reviewer-bot`, not from Ajay's account ([ADR-0019](docs/decisions/0019-reviews-as-reviewer-bot.md)). This replaces the way the agents-harness plugin posts one. Write the review to a file, then start the `bot-review` workflow:

```bash
gh api repos/ajaymuppuri/metrics-copilot/actions/workflows/bot-review.yml/dispatches -f ref=main \
  -f 'inputs[pr]=<number>' -f 'inputs[commit]=<full SHA reviewed>' -F 'inputs[body]=@review.md'
```

- Post it as soon as the review finishes, with findings or without. Line comments go in `-F 'inputs[comments]=@comments.json'` (the format is in `.github/workflows/bot-review.yml`).
- **An agent's reply to a review comment goes through the bot too** ([ADR-0020](docs/decisions/0020-replies-as-reviewer-bot.md)). Give the thread's first comment as `reply_to`, and leave `commit` and `comments` out:

  ```bash
  gh api repos/ajaymuppuri/metrics-copilot/actions/workflows/bot-review.yml/dispatches -f ref=main \
    -f 'inputs[pr]=<number>' -f 'inputs[reply_to]=<comment ID>' -F 'inputs[body]=@reply.md'
  ```

- The harness marker stays the first line of the body. **Leave `verdict=approve` out until Ajay has OK'd the approval:** it turns `harness/review` green. So `/harness:run-epic` also waits for that OK before it merges. The workflow never uses GitHub's own "Approve".
- The command only starts the workflow. Check that the review or reply appeared on the pull request. If the run failed, post it from the account you have, and tell Ajay why.
- All inputs together are limited to 65,535 characters.

## Git

- Work on a branch and open a pull request; don't commit to `main`.
- **Agents working in parallel each use their own git worktree**, not just their own branch in a shared checkout. A single person or agent working alone can use a plain branch. On Ajay's Mac, worktrees go in `~/code/worktrees/<repo>/<issue>`; set one up [as for a review](#how-to-run-it-for-review), not with `make install`.
- One topic per PR. The description says what changed, how it was tested, and what wasn't tested.
- **Don't push or open PRs unless the user asks.** Running `/harness:run-epic` (from the [agents-harness](https://github.com/ajaymuppuri/agents-harness) plugin, [ADR-0012](docs/decisions/0012-build-with-agents-harness.md)) is asking, for that epic's issues. Merging is up to the user, with one exception: `/harness:run-epic` merges its own PR once the reviewer agent approved the current head, no question to the user about that issue is open, and CI is green.
- Before pushing to an existing PR branch, check the PR is still open. Commits pushed after a merge never reach `main`.
