# ADR-0003: Ask back only when it changes the numbers; always cite the source

- **Status:** Accepted, refined by [ADR-0015](0015-team-aware-definitions.md)
- **Date:** 2026-12-21

## Context

Business questions are often ambiguous ("revenue last month": net or gross? which org? which currency?). Asking every time is slow and annoying; never asking produces confident wrong answers. Users can't tell from SQL which definition was used (ADR-0002).

## Decision

- Ask a clarifying question only when the possible readings give **meaningfully different numbers**. Otherwise answer with the most likely reading and **state the assumption**.
- **Every answer cites its source**: the certified metric used, or the `core_metrics` table the SQL read.

## Alternatives considered

- **Always ask when anything is ambiguous.** Safest, but adds a turn to most questions, which costs latency and tokens and frustrates users.
- **Always assume.** Fastest, but hides wrong readings from users who can't check them.

## Consequences

- Deciding "meaningfully different" needs context about what each term can mean: this is what the glossary (Phase 1) is for.
- Citation and ask-back behaviour are graded by a judge, 0-1 (ADR-0010).
