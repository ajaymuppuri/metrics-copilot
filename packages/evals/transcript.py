"""What one run of one question leaves behind: written by the agent runner, read by grading."""

from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict


class Outcome(StrEnum):
    COMPLETED = "completed"
    ERROR = "error"  # an API or MCP failure, not a wrong answer
    MAX_TURNS = "max_turns"
    MODEL_REFUSAL = "model_refusal"


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class ToolCall(Record):
    name: str
    input: dict[str, Any]
    result: str  # the text the model was given: JSON when the tool succeeded
    is_error: bool = False
    request: int = 0  # the place in `requests` of the reply that asked for this call
    seconds: float = 0.0  # 0 when the call never reached the server, as for an unknown tool
    agent: str = ""  # which agent made it; empty for the main conversation


class Usage(Record):
    """The tokens of one model request, or of several together."""

    input: int = 0
    output: int = 0
    cache_read: int = 0
    cache_write: int = 0
    cache_write_1h: int = 0  # the part of `cache_write` kept for an hour, which costs more

    def __add__(self, other: "Usage") -> "Usage":
        return Usage(**{n: getattr(self, n) + getattr(other, n) for n in Usage.model_fields})

    def __sub__(self, other: "Usage") -> "Usage":
        return Usage(**{n: getattr(self, n) - getattr(other, n) for n in Usage.model_fields})


class ModelRequest(Record):
    """One request to the model, and what its reply says beside the tool calls."""

    text: str = ""  # the main conversation's last text is the final answer
    # Of an agent's request, Claude Code gives neither the output tokens nor the time: both are 0.
    usage: Usage = Usage()
    # Claude Code's waits and retries included. A request that fails for good has no entry.
    seconds: float = 0.0
    agent: str = ""  # which agent made it; empty for the main conversation
    cost_usd: float | None = None  # see `prices`; None for an agent's, whose output isn't known


class Part(Record):
    """What one side of a question answered with agents used."""

    name: str
    requests: int
    tokens: Usage
    cost_usd: float | None = None


LEAD = "lead"  # the main conversation, when it has agents
AGENTS = "all agents"


class Check(Record):
    """What the check in code did with a question's answers (ADR-0039)."""

    sent_back: int = 0
    failed: str = ""  # why the last answer went out without passing; empty when it passed
    drafted: int = 0  # how many requests the first answer took, if it was sent back
    draft_seconds: float = 0.0
    draft_stop: str = "end_turn"  # "max_tokens" if the first answer was cut off


class Transcript(Record):
    question: str
    model: str
    outcome: Outcome
    error: str | None = None  # why, when the outcome is `error`
    final_text: str = ""
    tool_calls: list[ToolCall] = []
    stop_reason: str | None = None
    requests: list[ModelRequest] = []
    seconds: float = 0.0
    # What the same tokens would cost on the API, as Claude Code estimates it. A plan isn't charged.
    cost_usd: float | None = None
    # The tokens of the whole call by Claude Code's count, agents included. None if it gave none.
    whole: Usage | None = None
    check: Check | None = None  # None in a setup without one
    usage_limit: bool = False  # the `error` is that the plan's usage limit is reached

    @property
    def total_usage(self) -> Usage:
        """The tokens of the whole call."""
        return self.whole or self._seen()

    def _seen(self, agent: str | None = None) -> Usage:
        """The tokens of the requests that were seen, of all agents or of one."""
        found = (r.usage for r in self.requests if agent is None or r.agent == agent)
        return sum(found, Usage())

    @property
    def tokens_differ(self) -> bool:
        """Whether the requests that were seen don't add up to Claude Code's own count."""
        if self.whole is None:
            return False
        gap = self.whole - self._seen()
        if any(r.agent for r in self.requests):  # their output is in the whole count only
            gap = gap.model_copy(update={"output": min(gap.output, 0)})
        return gap != Usage()

    @property
    def parts(self) -> list[Part]:
        """The main conversation, all agents together, then each agent without its output tokens.

        Empty without agents.
        """
        names = list(dict.fromkeys(r.agent for r in self.requests if r.agent))
        if not names:
            return []

        def part(name: str, agent: str) -> Part:
            requests = [r for r in self.requests if r.agent == agent]
            costs = [r.cost_usd for r in requests]
            cost = None if None in costs else sum(costs)
            return Part(name=name, requests=len(requests), tokens=self._seen(agent), cost_usd=cost)

        lead, agents = part(LEAD, ""), [part(name, name) for name in names]
        if self.whole is None or self.tokens_differ:
            # What the agents used isn't known, and a request that is missing may be the lead's.
            return [lead.model_copy(update={"cost_usd": None}), *agents]
        together = Part(
            name=AGENTS,
            requests=sum(a.requests for a in agents),
            tokens=self.whole - lead.tokens,
            cost_usd=None if lead.cost_usd is None else self.cost_usd - lead.cost_usd,
        )
        return [lead, together, *agents]

    def draft(self) -> "Transcript | None":
        """The first answer, as if there were no check. None if it is the answer that was given.

        Its tokens are those of the requests that were seen. When Claude Code counted others, one
        may be missing here, so there is no cost.
        """
        if self.check is None or not self.check.drafted:
            return None
        requests = self.requests[: self.check.drafted]
        main = [r for r in requests if not r.agent]
        costs = [r.cost_usd for r in requests]
        return self.model_copy(
            update={
                "outcome": Outcome.COMPLETED,
                "stop_reason": self.check.draft_stop,
                "error": None,
                "final_text": main[-1].text,
                "requests": requests,
                "tool_calls": [c for c in self.tool_calls if c.request < len(requests)],
                "whole": None,
                "check": None,
                "seconds": self.check.draft_seconds,
                "cost_usd": None if self.tokens_differ or None in costs else sum(costs),
            }
        )
