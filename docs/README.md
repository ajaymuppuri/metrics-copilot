# Docs

Everything a person or agent needs to pick up this project without the original conversation.

- [`claude-setup.md`](claude-setup.md): registering the copilot's MCP server in Claude Desktop.
- [`plan.md`](plan.md): the phases, what each delivers, and status, then future ideas that aren't scheduled.
- [`decisions/`](decisions/): architecture decision records (ADRs), one per decision, with the alternatives considered. Start at the [index](decisions/README.md).
- [`background/podcast-notes.md`](background/podcast-notes.md): the podcast notes that inspired the project.
- [`background/metrics-platform-summary.md`](background/metrics-platform-summary.md): what the base repo contains and how this repo uses it.

Outside `docs/`: `packages/` holds the code (the eval harness is `packages/evals/`; the copilot, its MCP server and the knowledge graph `make graph` builds, is `packages/copilot/`) and `tests/` its pytest tests, [`evals/`](../evals/README.md) the eval format and the behaviour evals that hold for any data platform, `deployments/metrics-platform/` what is specific to metrics-platform (the pinned commit and where its checkout and lake are, with the lake tests, its golden evals and its recorded eval runs in `evals/runs/`), with `pyproject.toml` and `uv.lock` for the Python environment. The `Makefile`, `scripts/` and `.github/workflows/` hold the checks and CI ([ADR-0013](decisions/0013-git-workflow-like-metrics-platform.md)); [`AGENTS.md`](../AGENTS.md) lists every folder.

## How the design was made

Ajay listened to a Data Engineering Podcast episode on what context means for data and AI, and dictated notes. From those notes, the stack was agreed (semantic layer, MCP server serving context, evals from day one), and then the design was locked one question at a time, each with a default and the alternatives on the table. The first suggested dataset was a messy e-commerce one; reading metrics-platform showed it already held B2B SaaS billing and experiment data with certified metrics, so the project builds on that instead. Each answer became an ADR in `decisions/`.
