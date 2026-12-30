"""What tokens would cost on the API, for a part of a call: Claude Code gives the whole call only.

From https://platform.claude.com/docs/en/about-claude/pricing on 2026-12-30. A cost worked out here
counts only where the same prices give Claude Code's own figure for the whole call (ADR-0039).
"""

from dataclasses import dataclass

from evals.transcript import Usage


@dataclass(frozen=True)
class Price:
    """USD per million tokens. A cache write costs more when it is kept for an hour."""

    input: float
    output: float
    cache_read: float
    cache_write_5m: float
    cache_write_1h: float


PRICES = {"claude-sonnet-5-6": Price(2, 10, 0.10, 2.50, 4)}


def cost(usage: Usage, model: str) -> float | None:
    """None for a model without a price here."""
    if (price := PRICES.get(model)) is None:
        return None
    return (
        usage.input * price.input
        + usage.output * price.output
        + usage.cache_read * price.cache_read
        + (usage.cache_write - usage.cache_write_1h) * price.cache_write_5m
        + usage.cache_write_1h * price.cache_write_1h
    ) / 1_000_000
