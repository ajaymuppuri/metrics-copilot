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


class Usage(Record):
    """The tokens of one model request."""

    input: int = 0
    output: int = 0
    cache_read: int = 0
    cache_write: int = 0


class Transcript(Record):
    question: str
    model: str
    outcome: Outcome
    error: str | None = None  # why, when the outcome is `error`
    final_text: str = ""
    tool_calls: list[ToolCall] = []
    stop_reason: str | None = None
    requests: list[Usage] = []
    seconds: float = 0.0

    @property
    def total_usage(self) -> Usage:
        """The tokens of all requests together."""
        return Usage(
            **{name: sum(getattr(r, name) for r in self.requests) for name in Usage.model_fields}
        )
