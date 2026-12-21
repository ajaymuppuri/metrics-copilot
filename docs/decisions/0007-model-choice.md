# ADR-0007: Users pick the model; evals compare Sonnet and Haiku

- **Status:** Accepted
- **Date:** 2026-12-21

## Context

In the Claude app, users choose the model (ADR-0006). The podcast stressed cost and token efficiency: better context might let a cheaper model do the job.

## Decision

Don't pin a model for users. The eval harness runs the same set on Sonnet and Haiku to test whether better context lets the cheaper model pass.

## Alternatives considered

- **Claude plus a separate cheaper baseline model** (the starting default). Narrowed to Haiku as the cheaper model, so both runs use Claude and the same MCP tool path as the app.

## Consequences

- The harness takes the model as a parameter, and reports compare models side by side (Phase 3).
- Efficiency is compared only among passing answers (ADR-0010), so a cheap wrong model can't look good.
