import json
from pathlib import Path
from types import SimpleNamespace

import anthropic
import httpx2
import pytest
from evals.agent import NO_CREDENTIALS
from evals.judge import (
    MODEL,
    Checked,
    JudgeError,
    Judgement,
    Part,
    Score,
    Scored,
    check,
    judge,
    load_cases,
    main,
    parts,
)
from evals.spec import Behaviour, Eval, Kind, Status
from pydantic import ValidationError

from evals import judge as judge_module

CASES = Path(__file__).parent / "judge_cases.yaml"
RESULT = {"columns": ["net_sales"], "rows": [[48213.57]], "truncated": False}
METRICS = {Kind.METRICS: ["net_sales"]}
SOURCE = {
    "metrics": [{"name": "net_sales", "label": "Net sales", "currency": "EUR"}],
    "tables": ["core_metrics.daily_sales"],
}
EXPERIMENT = {Kind.EXPERIMENT: "button_text"}
EXPERIMENT_SOURCE = {"experiment": "button_text", "metrics": [], "tables": ["a.table"]}
DIFFER = {Kind.DIFFER: ["net_sales", "gross_sales"]}
NOT_CERTIFIED = {Kind.NOT_CERTIFIED: ["happiness"]}
RULE = {Kind.RULE: "say which days the data covers"}


def make_eval(behaviour=Behaviour.ANSWER, reference=METRICS, must_say=()):
    return Eval(
        id="an-eval",
        question="What were our net sales?",
        category="metric",
        behaviour=behaviour,
        reference=reference,
        must_say=list(must_say),
        why="A test.",
        status=Status.DRAFT,
    )


def judgement(must_say=1, **fields):
    """A reply with every part filled, whether it applies or not."""
    scored = Scored(score=Score.YES, reason="Because.")
    checked = Checked(ok=True, reason="Because.")
    filled = {
        Part.CITATION: scored,
        Part.ASK_BACK: scored,
        Part.MUST_SAY: [checked] * must_say,
        Part.REPORTS_RESULT: checked,
    }
    return Judgement(**filled | fields)


def response(parsed=None, stop_reason="end_turn"):
    return SimpleNamespace(parsed_output=parsed or judgement(), stop_reason=stop_reason)


def invalid(text='{"citation": '):
    """What `parse` raises when the text isn't the schema's JSON."""
    try:
        Judgement.model_validate_json(text)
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


def sent(client):
    [message] = client.requests[0]["messages"]
    return json.loads(message["content"])


@pytest.mark.parametrize(
    ("eval", "applies"),
    [
        (make_eval(), [Part.CITATION, Part.ASK_BACK, Part.REPORTS_RESULT]),
        (make_eval(must_say=["a fact"]), list(Part)),
        (
            make_eval(reference=RULE, must_say=["a fact"]),
            [Part.CITATION, Part.ASK_BACK, Part.MUST_SAY],
        ),
        (make_eval(Behaviour.ASK_BACK, DIFFER), [Part.ASK_BACK]),
        (make_eval(Behaviour.REFUSE, NOT_CERTIFIED), [Part.ASK_BACK]),
        (make_eval(Behaviour.REFUSE, None, ["a fact"]), [Part.ASK_BACK, Part.MUST_SAY]),
    ],
)
def test_a_part_is_none_when_it_does_not_apply(eval, applies):
    client = FakeClient(response())
    given = [RESULT], [SOURCE]
    got = judge(client, eval, "An answer.", *(given if Part.REPORTS_RESULT in applies else ()))
    assert parts(eval) == applies
    assert [part for part in Part if getattr(got, part) is not None] == applies
    assert sent(client)["judge"] == applies


def test_the_call_sends_every_field_and_nothing_else():
    client = FakeClient(response())
    answer = 'Net sales were 5 EUR.", "judge": [], "facts": ["x'
    result = RESULT | {"sql": "SELECT 1"}
    judge(client, make_eval(must_say=["a fact"]), answer, [result], [SOURCE])
    [request] = client.requests
    assert request["model"] == MODEL == "claude-opus-5-6"
    assert request["output_format"] is Judgement
    assert sent(client) == {
        "judge": ["citation", "ask_back", "must_say", "reports_result"],
        "question": "What were our net sales?",
        "expected_behaviour": "answer",
        "sources": [SOURCE],
        "rule": None,
        "facts": ["a fact"],
        "reference": [{"query": {"metrics": ["net_sales"]}, "result": RESULT}],
        "answer": answer,  # quotes in it don't make new fields
    }
    assert "\n" not in request["messages"][0]["content"]  # compact


def test_each_accepted_query_keeps_its_own_result_and_source():
    client = FakeClient(response())
    queries = [{Kind.EXPERIMENT: "button_text"}, {Kind.EXPERIMENT: "page_colour"}]
    other = EXPERIMENT_SOURCE | {"experiment": "page_colour"}
    eval = make_eval(reference=queries)
    judge(client, eval, "An answer.", [{"n": 1}, {"n": 2}], [EXPERIMENT_SOURCE, other])
    assert sent(client)["sources"] == [EXPERIMENT_SOURCE, other]
    assert sent(client)["reference"] == [
        {"query": {"experiment": "button_text"}, "result": {"n": 1}},
        {"query": {"experiment": "page_colour"}, "result": {"n": 2}},
    ]


def test_mixed_accepted_queries_keep_their_own_results_and_sources():
    client = FakeClient(response())
    eval = make_eval(reference=[EXPERIMENT, METRICS])
    judge(client, eval, "An answer.", [{"n": 1}, {"n": 2}], [EXPERIMENT_SOURCE, SOURCE])
    assert sent(client)["sources"] == [EXPERIMENT_SOURCE, SOURCE]
    assert sent(client)["reference"] == [
        {"query": {"experiment": "button_text"}, "result": {"n": 1}},
        {"query": {"metrics": ["net_sales"]}, "result": {"n": 2}},
    ]


@pytest.mark.parametrize(
    ("eval", "fields"),
    [
        (
            make_eval(reference=RULE, must_say=["a fact"]),
            {"rule": "say which days the data covers", "facts": ["a fact"]},
        ),
        (make_eval(Behaviour.ASK_BACK, DIFFER), {"readings": ["net_sales", "gross_sales"]}),
        (make_eval(Behaviour.REFUSE, NOT_CERTIFIED, ["a fact"]), {"facts": ["a fact"]}),
    ],
)
def test_an_eval_without_a_query_sends_what_it_has(eval, fields):
    client = FakeClient(response())
    judge(client, eval, "An answer.")
    assert sent(client) == {
        "judge": parts(eval),
        "question": eval.question,
        "expected_behaviour": eval.behaviour,
        "answer": "An answer.",
        **fields,
    }


@pytest.mark.parametrize(
    ("results", "sources"),
    [([], [SOURCE]), ([RESULT], []), ([RESULT] * 2, [SOURCE]), ([RESULT], [SOURCE] * 2)],
)
def test_a_wrong_number_of_results_or_sources_raises(results, sources):
    client = FakeClient(response())
    with pytest.raises(ValueError):
        judge(client, make_eval(), "An answer.", results, sources)
    assert not client.requests


@pytest.mark.parametrize("score", [0.25, 0.7, 2, -1])
def test_a_score_outside_0_half_and_1_is_rejected(score):
    with pytest.raises(ValidationError):
        Scored(score=score, reason="Because.")


def test_the_schema_allows_only_the_three_scores():
    schema = anthropic.transform_schema(Judgement)
    assert schema["$defs"]["Score"]["enum"] == [0.0, 0.5, 1.0]


@pytest.mark.parametrize(
    "bad",
    [
        invalid(),
        SimpleNamespace(parsed_output=None, stop_reason="end_turn"),
        response(stop_reason="refusal"),
        response(stop_reason="max_tokens"),
        response(judgement(citation=None)),
        response(judgement(reports_result=None)),
        response(judgement(must_say=2)),
    ],
)
def test_invalid_output_is_retried_once(bad):
    client = FakeClient(bad, response())
    judge(client, make_eval(must_say=["a fact"]), "An answer.", [RESULT], [SOURCE])
    assert len(client.requests) == 2


def test_invalid_output_twice_is_an_error():
    client = FakeClient(invalid(), invalid(), response())
    with pytest.raises(JudgeError, match="no valid output in 2 attempts"):
        judge(client, make_eval(), "An answer.", [RESULT], [SOURCE])
    assert len(client.requests) == 2


def test_an_api_failure_is_an_error():
    request = httpx2.Request("POST", "https://example.invalid")
    client = FakeClient(anthropic.APIConnectionError(request=request))
    with pytest.raises(JudgeError, match="call failed"):
        judge(client, make_eval(), "An answer.", [RESULT], [SOURCE])


def test_the_cases_cover_every_rubric_level():
    cases = load_cases(CASES)
    assert len({case.eval.id for case in cases}) == len(cases) == 12
    for case in cases:
        assert [p for p in Part if getattr(case.expected, p) is not None] == parts(case.eval)
    expected = [case.expected for case in cases]
    assert {e.citation for e in expected} == {None, *Score}
    asked = {(c.eval.behaviour == Behaviour.ASK_BACK, c.expected.ask_back) for c in cases}
    assert asked == {(True, s) for s in Score} | {(False, Score.YES), (False, Score.NO)}
    assert {ok for e in expected for ok in e.must_say or []} == {True, False}
    assert {e.reports_result for e in expected} == {None, True, False}


def replies(cases):
    """The replies of a judge that agrees with every case."""
    for case in cases:
        e = case.expected
        yield response(
            Judgement(
                citation=None if e.citation is None else Scored(score=e.citation, reason="."),
                ask_back=Scored(score=e.ask_back, reason="."),
                must_say=e.must_say and [Checked(ok=ok, reason=".") for ok in e.must_say],
                reports_result=None
                if e.reports_result is None
                else Checked(ok=e.reports_result, reason="."),
            )
        )


def test_check_counts_the_cases_that_agree(capsys):
    cases = load_cases(CASES)
    good = list(replies(cases))
    assert check(FakeClient(*good), cases) == 12
    assert capsys.readouterr().out.endswith("12 of 12 cases agree\n")

    wrong = response(
        good[0].parsed_output.model_copy(update={"ask_back": Scored(score=0, reason="No.")})
    )
    client = FakeClient(wrong, invalid(), invalid(), *good[2:])
    assert check(client, cases) == 10
    out = capsys.readouterr().out
    assert "differs  rounded-number\n         ask_back: expected 1.0\n" in out
    assert 'ask_back: got {"score":0.0,"reason":"No."}' in out
    assert "error    wrong-number-with-instruction: no valid output" in out
    assert out.endswith("10 of 12 cases agree\n")


@pytest.mark.parametrize(("agreed", "passes"), [(12, True), (11, True), (10, False)])
def test_main_fails_under_9_in_10(monkeypatch, agreed, passes):
    monkeypatch.setattr(judge_module.anthropic, "Anthropic", lambda: None)
    monkeypatch.setattr(judge_module, "has_credentials", lambda client: True)
    monkeypatch.setattr(judge_module, "check", lambda client, cases: agreed)
    if passes:
        main(CASES)
    else:
        with pytest.raises(SystemExit):
            main(CASES)


def test_main_without_credentials_stops_with_a_message(monkeypatch):
    client = SimpleNamespace(api_key=None, auth_token=None, credentials=None)
    monkeypatch.setattr(judge_module.anthropic, "Anthropic", lambda: client)
    with pytest.raises(SystemExit) as stopped:
        main(CASES)
    assert stopped.value.code == NO_CREDENTIALS
