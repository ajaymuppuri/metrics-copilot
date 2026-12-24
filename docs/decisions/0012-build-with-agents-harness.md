# ADR-0012: Build the epic's issues with the agents-harness plugin

- **Status:** Accepted; `harness-review.yml` is no longer an unchanged copy ([ADR-0019](0019-reviews-as-reviewer-bot.md))
- **Date:** 2026-12-21

## Context

Ajay already builds epics in [metrics-platform](https://github.com/ajaymuppuri/metrics-platform) with `/harness:run-epic`. It started there as a repo skill (`.claude/skills/run-epic/`, with `implementer` and `reviewer` agents) and was later moved into the [agents-harness](https://github.com/ajaymuppuri/agents-harness) Claude Code plugin, so every repo uses one copy. metrics-platform now keeps only what is specific to it: the merge rule in `AGENTS.md`, the "When planning / When reviewing" checklists, and a copy of the plugin's `harness-review.yml` workflow.

What `/harness:run-epic <epic> [issues]` does:

1. Picks up to three unblocked sub-issues of the epic (every `Depends on` issue closed, no open PR for it, no code file shared with another issue in the round).
2. Starts a Sonnet `implementer` per issue, each in its own git worktree on a `build/issue-<n>-<name>` branch.
3. Has an Opus `reviewer` check each branch before any PR; at most two fix rounds, then it hands the open findings to Ajay.
4. Pushes and opens a PR (`Closes #<n>`, `Part of #<epic>`), and sends CI failures back to the implementer.
5. Merges the PR itself only when the last review approved the current head, no question to Ajay about that issue is open, and CI is green. Otherwise Ajay merges.

`/harness:plan-epic` is the planning half; this repo's epic (#1) and phases (#2 to #6) were already written by hand.

## Decision

Use the agents-harness plugin here the same way metrics-platform does:

- Install the plugin; don't copy the skill or agents into this repo.
- Put the repo-specific rules in `AGENTS.md`: the merge exception, worktrees for parallel agents, and "When planning, also decide" / "When reviewing, also check" lists built from this repo's non-negotiable rules.
- Copy the plugin's `.github/workflows/harness-review.yml` unchanged, so the reviewer's verdict becomes the `harness/review` commit status.

## Alternatives considered

- **Copy the old `.claude/skills/run-epic/` and agents into this repo.** Works without installing anything, but forks a copy that metrics-platform deliberately removed; fixes to the plugin wouldn't reach it.
- **Build by hand, one PR at a time.** No setup, but loses the independent Opus review and the parallel worktrees that already work in metrics-platform.

## Consequences

- Running `/harness:run-epic 1` is asking for pushes and PRs on that epic's issues, as in metrics-platform.
- The phases are coarse: each says it "may be several PRs" ([ADR-0011](0011-pace-and-phasing.md)), but run-epic builds one issue per PR. Before running it on a phase, split that phase into smaller sub-issues with `Depends on` lines, or limit it to one issue at a time.
- Evals an implementer drafts stay drafts until Ajay reviews them one by one ([ADR-0009](0009-eval-authoring.md)). An approved review and an auto-merge don't count as that review.
- The repo has no CI yet, so nothing makes "CI is green" true until Phase 0 adds one. Until then Ajay merges.
- The `harness/review` status only gates merges if a branch ruleset requires it (and `test`, once CI exists). That is a GitHub setting, not part of this change.
- The plugin keeps review notes under `.harness/`; they are committed, as in metrics-platform.
