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


class Usage(Record):
    """The tokens of one model request, or of several together."""

    input: int = 0
    output: int = 0
    cache_read: int = 0
    cache_write: int = 0


class ModelRequest(Record):
    """One request to the model, and what its reply says beside the tool calls."""

    text: str = ""  # the last request's text is the final answer
    usage: Usage = Usage()
    # Claude Code's waits and retries included. A request that fails for good has no entry.
    seconds: float = 0.0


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
    usage_limit: bool = False  # the `error` is that the plan's usage limit is reached

    @property
    def total_usage(self) -> Usage:
        """The tokens of all requests together."""
        return Usage(
            **{
                name: sum(getattr(r.usage, name) for r in self.requests)
                for name in Usage.model_fields
            }
        )
