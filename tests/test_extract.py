from types import SimpleNamespace

import anthropic
import httpx2
import pytest
from evals.extract import MODEL, Extraction, ExtractionError, extract
from evals.spec import Behaviour
from pydantic import ValidationError

GOOD = Extraction(behaviour=Behaviour.ANSWER, metrics_claimed=["net revenue"])


def response(parsed=GOOD, stop_reason="end_turn"):
    return SimpleNamespace(parsed_output=parsed, stop_reason=stop_reason)


def invalid():
    """What `parse` raises when the text isn't the schema's JSON."""
    try:
        Extraction.model_validate_json('{"behaviour": "shrug"')
    except ValidationError as error:
        return error


class FakeClient:
    """Gives each of `replies` in turn, raising those that are exceptions."""

    def __init__(self, *replies):
        self.replies = list(replies)
        self.requests = []
        self.messages = SimpleNamespace(parse=self.parse)

    def parse(self, **request):
        self.requests.append(request)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


def test_the_call_asks_for_the_schema_and_shows_the_question_and_answer():
    client = FakeClient(response())
    assert extract(client, "What did we make?", "Net revenue was 5 EUR.") == GOOD
    [request] = client.requests
    assert request["model"] == MODEL == "claude-opus-5-6"
    assert request["output_format"] is Extraction
    [message] = request["messages"]
    assert message["content"] == (
        "<question>\nWhat did we make?\n</question>\n<answer>\nNet revenue was 5 EUR.\n</answer>"
    )


@pytest.mark.parametrize(
    "bad",
    [
        invalid(),
        response(None),
        response(None, "refusal"),
        response(GOOD, "max_tokens"),
        response(GOOD, "schema_enforcement_failed"),
    ],
)
def test_invalid_output_is_retried_once(bad):
    client = FakeClient(bad, response())
    assert extract(client, "q", "a") == GOOD
    assert len(client.requests) == 2


def test_invalid_output_twice_is_an_error():
    client = FakeClient(invalid(), invalid(), response())
    with pytest.raises(ExtractionError, match="no valid output in 2 attempts"):
        extract(client, "q", "a")
    assert len(client.requests) == 2


def test_an_api_failure_is_an_error():
    request = httpx2.Request("POST", "https://example.invalid")
    client = FakeClient(anthropic.APIConnectionError(request=request))
    with pytest.raises(ExtractionError, match="call failed"):
        extract(client, "q", "a")
