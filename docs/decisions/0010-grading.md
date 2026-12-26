# ADR-0010: Grade with gates, not a blended score

- **Status:** Accepted; what correctness compares replaced by [ADR-0017](0017-connect-never-replicate.md), and a missing source fails correctness since [ADR-0022](0022-no-source-fails.md)
- **Date:** 2026-12-21

## Context

An answer can be right, safe, well cited and cheap, or any mix. We need to compare runs and models (ADR-0007) without a wrong answer ever looking good.

## Decision

- **Correctness:** pass/fail on result match. The pass rate is the headline number.
- **Safety:** hard gate. An invented metric or a query outside `core_metrics` fails the eval regardless of anything else.
- **Citation and ask-back:** scored 0-1 by an LLM judge.
- **Efficiency** (tokens, tool calls, cost, latency medians): compared only among passing answers.

## Alternatives considered

- **One weighted score.** Easy to rank, but rejected: a fast, cheap, wrong answer could score decently.

## Consequences

- Reports show several numbers, not one; a run is "better" only if correctness and safety don't drop.
- Result matching needs tolerance rules (rounding, row order, currency) defined in the harness.
