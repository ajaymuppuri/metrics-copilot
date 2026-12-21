# metrics-copilot

Metrics Context Engine: lets business teams ask questions in Claude about the metrics in [metrics-platform](https://github.com/ajaymuppuri/metrics-platform), with evals that prove the answers are right.

No code yet: `make test` checks the docs, and `make install` sets up the git hook. Start with [`AGENTS.md`](AGENTS.md), then [`docs/plan.md`](docs/plan.md) and the [decision records](docs/decisions/).

## Build with Claude Code

Epic [#1](https://github.com/ajaymuppuri/metrics-copilot/issues/1)'s issues are built by agents with the [agents-harness](https://github.com/ajaymuppuri/agents-harness) plugin ([ADR-0012](docs/decisions/0012-build-with-agents-harness.md)); its README says how to install it. Start Claude Code in the repo with `claude --model opus`. It needs `gh`, logged in.

1. `/harness:run-epic 1`: takes up to three unblocked issues. For each, Sonnet implements it in its own worktree, Opus reviews it, and a PR is opened. Add issue numbers to limit it to those: `/harness:run-epic 1 2`.
2. Claude merges a PR itself only when the Opus review approved it, no question to you about that issue is open, and CI is green. Otherwise you review and merge. Then run `/harness:run-epic 1` again for the issues that unblocks.
