# ADR-0044: Compare several runs at once, and leave pieces of context out for a run

- **Status:** Accepted
- **Date:** 2026-12-31

## Context

Phase 3 asks which model to use ([ADR-0007](0007-model-choice.md)) and which context is worth its tokens. `make eval-compare` takes two runs and says which is worse. Its medians are over each run's own passing answers, so a model that passes only the easy evals looks cheap. Nothing can be left out of `get_context` for a run.

## Decision

**`make eval-compare NAMES=<run>,<run>,...` puts two or more runs side by side,** over the evals that all of them graded. Efficiency is given twice: over each run's own passing answers, and over the evals that pass every time in all of them. It names the evals that pass in some repeats and not in others. It gives no verdict: Ajay chooses the model.

**`make eval CONTEXT_OFF=<piece>,...` leaves pieces out of `get_context`:** `adr`, `columns`, `dimensions`, `glossary`, `measures`, `movers` (the metrics that can move one) and `uncertified` (the names of metrics that aren't certified). The run records it. The report gives the median length of each tool's results.

- **A piece is left out of the answer, not of the graph.** Without `measures`, a metric still finds its table.
- **What hangs on a piece changes with it,** so a run measures both together:
  - Without `dimensions`, their columns go too, and another match can take a freed place.
  - Without `glossary`, the metrics found only through a term go too, with what can move them.
  - Without `uncertified`, a longer name can find the term inside it: "monthly recurring revenue" then finds `revenue`.
- **Only an eval run leaves something out.** It is an argument of the server, which no other command gives, and not a variable that a shell could hold.

## Alternatives considered

- **`MODELS=<a>,<b>` for one command that runs several models.** The plan's limit can end a run, and two commands can be started hours apart.
- **Extend A and B to more runs.** Their report is about what changed from one to the other, with a verdict.
- **Results' length in tokens.** Only the API counts them, and characters show the same difference.
- **Switches for the server's instructions and tool descriptions too.** They hold the rules on safety. That is a question of its own.

## Consequences

- The instructions still mention a piece that is left out, such as `moved_by`.
- With few evals, or few that all runs pass, a difference can be chance. The report says so.
