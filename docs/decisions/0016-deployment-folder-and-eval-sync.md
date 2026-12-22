# ADR-0016: One folder per data platform, and a pull request when metrics-platform changes

- **Status:** Accepted (not built yet; issues [#54](https://github.com/ajaymuppuri/metrics-copilot/issues/54) and [#55](https://github.com/ajaymuppuri/metrics-copilot/issues/55), and the folder paths in #10 to #51); the eval lake's build and the check of stored answers replaced by [ADR-0017](0017-connect-never-replicate.md)
- **Date:** 2026-12-22

## Context

The golden evals hold metrics-platform's numbers, and the glossary its metric names. Ajay asked whether that belongs in this repo, and also doubted that metrics-platform should hold it: its job is to host metrics, and it knows nothing about the copilot.

Keeping the evals here raises a second question: how do they stay right when metrics-platform changes? Ajay doesn't need that to be instant. He wants a simple way to see what changed and apply it to the evals.

## Decision

### Where things live

Everything stays in this repo. What depends on one data platform goes in one folder; the rest stays generic.

```
packages/                     # engine: MCP server, graph, eval runner
evals/behaviour/              # rule tests that hold for any data platform
deployments/
  metrics-platform/
    source.yaml               # repo, branch, pinned commit, tables Claude may read
    build_lake.py             # builds the eval lake from its fixtures
    glossary.yaml             # "revenue" and its readings, per team
    users.yaml                # dummy user to team
    evals/golden/             # questions with expected answers
    evals/runs/               # recorded runs
```

- **metrics-platform stays unaware of the copilot.** Nothing is added to it: no workflow, token or mention.
- **The engine takes the folder as a parameter** (`DEPLOYMENT` in the `Makefile`, default `metrics-platform`). Code in `packages/` never names a deployment, and a test checks that.
- `evals/behaviour/` is for questions that need no knowledge of the data, such as asking for a made-up metric. MRR and churn are golden evals: another platform may certify them.
- ADR-0015's `context/users.yaml` and the glossary beside it move here. The rest of that decision stands, including that teams and certified metrics are read from metrics-platform and never copied.

### How the evals stay in sync

1. **The commit is pinned** in `source.yaml`. Evals run only against that version, so a change in metrics-platform can't break anything here by itself.
2. **A workflow in this repo looks for new commits,** every Monday and whenever Ajay clicks "Run workflow". If there are any, it opens one pull request that moves the pin. While that one is open it does nothing.
3. **The pull request says what to do.** It lists the evals whose stored answer no longer matches, the ones to read again by hand, and the metrics, dimensions, teams and decision records that changed. New metrics are marked "no eval yet".
4. **The answer check is free.** Each eval says how to look its numbers up in metrics-platform (`check`), and a script compares them. No Claude and no API key. It runs in CI, so the pull request stays red until the evals are right.
5. **Ajay decides, in that pull request.** Claude can make the edits when asked. A new expected value is worked out by hand, with its derivation ([ADR-0009](0009-eval-authoring.md)), not pasted from the report. A changed eval goes back to `draft` until Ajay approves it. Ajay merges.

A paid eval run is never started by this. Ajay asks for one when the change could affect answers.

## Alternatives considered

- **Keep the evals in metrics-platform.** They would change in the same pull request as the metric, but that repo would have to know about the copilot.
- **A separate repo for the evals.** Clean, but a third repo to keep in step for one person. The folder can become a repo later.
- **metrics-platform's CI notifies this repo, or fails when an eval breaks.** Instant, but needs a token there and ties the two together. Ajay doesn't need instant.
- **No pin, always use the latest commit.** No pull request to merge, but a run's numbers could change without a change here, and runs couldn't be compared.
- **Update the expected values automatically.** Less work, but a bug in metrics-platform would become the right answer.
- **Only a button, or a daily check.** A button alone is easy to forget, and daily is more often than needed. The schedule is one line to change.

## Consequences

- metrics-platform can be up to a week ahead of the evals. That is safe because of the pin.
- The eval lake is built from metrics-platform's hand-written fixtures. The check sees a changed rule only if it changes a number there, so the report lists changed definitions too.
- Some evals only state facts and have no number to check. They are marked `manual` and listed when a metric they cite changes.
- Runs on different pins compare only on the evals that didn't change. Each run records its commit.
- Ajay has to allow GitHub Actions to create pull requests once (Settings > Actions > General), and approve the CI run on each sync pull request, because GitHub holds runs on pull requests that a workflow opened.
- GitHub turns scheduled workflows off after 60 days without activity in a public repo. The button in the Actions tab turns it back on.
