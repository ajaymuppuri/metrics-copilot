import pytest
from evals.extract import MODEL, Extraction, ExtractionError, extract
from evals.spec import Behaviour

from evals import claude

GOOD = Extraction(behaviour=Behaviour.ANSWER, metrics_claimed=["net revenue"])


@pytest.fixture
def replies(monkeypatch):
    """Gives each of the replies in turn, raising those that are exceptions."""
    given, requests = [], []

    def structured(prompt, schema, **options):
        requests.append({"prompt": prompt, "schema": schema} | options)
        reply = given.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return (reply, "") if reply else (None, "not the schema's shape")

    monkeypatch.setattr(claude, "structured", structured)
    return given, requests


def test_the_call_asks_for_the_schema_and_shows_the_question_and_answer(replies):
    given, requests = replies
    given.append(GOOD)
    assert extract("What did we make?", "Net revenue was 5 EUR.") == GOOD
    [request] = requests
    assert request["model"] == MODEL == "claude-opus-5-6"
    assert (request["schema"], request["effort"]) == (Extraction, "medium")
    assert request["prompt"] == (
        "<question>\nWhat did we make?\n</question>\n<answer>\nNet revenue was 5 EUR.\n</answer>"
    )


def test_invalid_output_is_retried_once(replies):
    given, requests = replies
    given += [None, GOOD]
    assert extract("q", "a") == GOOD
    assert len(requests) == 2


def test_invalid_output_twice_is_an_error(replies):
    given, requests = replies
    given += [None, None, GOOD]
    with pytest.raises(ExtractionError, match="no valid output in 2 attempts"):
        extract("q", "a")
    assert len(requests) == 2


def test_a_failed_call_is_an_error(replies):
    replies[0].append(claude.ClaudeError("no connection"))
    with pytest.raises(ExtractionError, match="call failed"):
        extract("q", "a")


def test_a_usage_limit_stays_a_usage_limit(replies):
    replies[0].append(claude.UsageLimit("hit"))
    with pytest.raises(claude.UsageLimit):
        extract("q", "a")
