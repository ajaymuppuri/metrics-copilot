# ADR-0002: Users are non-technical business teams

- **Status:** Accepted
- **Date:** 2026-12-21

## Context

Who asks the questions decides how much the copilot can lean on the user to fix a bad answer. The podcast stressed that non-technical users with many MCP servers connected will use an agent in ways nobody designed for.

## Decision

Design for non-technical business teams (PMs, business folks) who don't write SQL and can't check SQL.

## Alternatives considered

- **Data analysts.** They can read the SQL and catch mistakes, so wrong answers cost less; but that hides problems the real audience would hit.

## Consequences

- Answers must be plain-language, show the number, and cite where it came from; SQL is shown for transparency, not for the user to debug.
- Safety matters more than flexibility: the copilot must refuse rather than guess (ADR-0004, ADR-0005).
- Evals include vague and unexpected phrasings, not just clean metric names.
