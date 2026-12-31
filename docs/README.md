# Docs

Everything a person or agent needs to pick up this project without the original conversation.

- [`claude-setup.md`](claude-setup.md): registering the copilot's MCP server in Claude Desktop, `make chat` in Claude Code, and the web page of `make web`.
- [`plan.md`](plan.md): the phases, what each delivers, and status, then future ideas that aren't scheduled.
- [`results/`](results/): what the eval runs of each phase showed: the [baseline](results/phase-0-baseline.md), [Phase 1](results/phase-1-context.md) and [Phase 2](results/phase-2-sql.md).
- [`decisions/`](decisions/): architecture decision records (ADRs), one per decision, with the alternatives considered. Start at the [index](decisions/README.md).
- [`background/podcast-notes.md`](background/podcast-notes.md): the podcast notes that inspired the project.
- [`background/metrics-platform-summary.md`](background/metrics-platform-summary.md): what the base repo contains and how this repo uses it.

Outside `docs/`: `packages/` holds the code (the eval harness is `packages/evals/`; the copilot, its MCP server and the knowledge graph `make graph` builds, is `packages/copilot/`) and `tests/` its pytest tests, [`evals/`](../evals/README.md) the eval format and the behaviour evals that hold for any data platform, `deployments/metrics-platform/` what is specific to metrics-platform (the pinned commit and where its checkout and lake are, its made-up users and their teams in `users.yaml`, its glossary, which metric can move which in `relationships.yaml`, with the lake tests, its golden evals and its recorded eval runs in `evals/runs/`), with `pyproject.toml` and `uv.lock` for the Python environment. The `Makefile`, `scripts/` and `.github/workflows/` hold the checks and CI ([ADR-0013](decisions/0013-git-workflow-like-metrics-platform.md)); [`AGENTS.md`](../AGENTS.md) lists every folder.

## Adding a glossary term

A deployment's `glossary.yaml` lists the words that can mean more than one thing ([ADR-0026](decisions/0026-glossary.md)). Add one entry per term:

- `term`: the word, and `also`: other words for it.
- `readings`: two or more, each with a `meaning` in plain words and `points_to`, the name of one certified metric or dimension. `default: true` marks the one to assume; at most one has it.
- A reading's `teams` (optional): the teams that use the term that way, as the graph names them. A team is on at most one reading of a term. A user of that team gets this reading without being asked ([ADR-0015](decisions/0015-team-aware-definitions.md)). Give none when the readings need no question back.
- `ask_back`: `true` to ask which reading is meant, when the numbers differ and none is the obvious one ([ADR-0003](decisions/0003-ambiguity-and-citation.md)).
- `why`: the reason for that choice. Leave out numbers from the lake: they change.

A metric the platform doesn't certify, whose written-out name would match a term or a certified metric by accident, gets an entry too: `uncertified`, its name, and `also`, its other wordings. `get_context` then says it isn't certified, and doesn't match the words inside it.

Ajay confirms every reading, default, team, ask-back choice and uncertified name. Then run `make graph`: it fails on a reading's name or team that isn't in the graph, and on an uncertified name that a certified metric has as its name, label or synonym.

## Adding a relationship

A deployment's `relationships.yaml` lists which metric can move which, so that Claude knows where to look when a number rose or fell ([ADR-0040](decisions/0040-linking-product-to-revenue.md)). Add one entry per pair:

- `metric`: the certified metric that moves, and `moved_by`: the certified metric that can move it.
- `why`: the reason in plain words. Say what can happen, never that it did, and leave out what a product change led to: Claude has to find that.
- `delay`: how long it takes, such as "same day".

Ajay confirms every entry. Then run `make graph`: it fails on a metric that isn't in the graph and on a pair that is listed twice.

## Adding a warning about the data

Two lists in a deployment's `source.yaml` ([ADR-0043](decisions/0043-missing-days-and-changed-counts.md)):

- `daily_rows`: a kind of row that comes nearly every day. The copilot then warns when it has none for three days in a row.
- `counting_changes`: the day from which a metric counts something else, and what. Say only how it is counted.

## How the design was made

Ajay listened to a Data Engineering Podcast episode on what context means for data and AI, and dictated notes. From those notes, the stack was agreed (semantic layer, MCP server serving context, evals from day one), and then the design was locked one question at a time, each with a default and the alternatives on the table. The first suggested dataset was a messy e-commerce one; reading metrics-platform showed it already held B2B SaaS billing and experiment data with certified metrics, so the project builds on that instead. Each answer became an ADR in `decisions/`.
