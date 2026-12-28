import json
from pathlib import Path

import pytest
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

from evals import claude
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


def make_eval(behaviour=Behaviour.ANSWER, reference=METRICS, must_say=(), user=None):
    return Eval(
        id="an-eval",
        question="What were our net sales?",
        user=user,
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


def response(parsed=None):
    return parsed or judgement(), ""


def invalid():
    """A reply that isn't the schema's shape."""
    return None, "not the schema's shape"


class FakeClaude:
    """Stands in for `claude.structured`: gives each of `replies` in turn, raising those that are
    exceptions.
    """

    def __init__(self, *replies):
        self.replies = list(replies)
        self.requests = []

    def __call__(self, prompt, schema, **options):
        self.requests.append({"prompt": prompt, "schema": schema} | options)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


@pytest.fixture
def scripted(monkeypatch):
    def script(*replies):
        fake = FakeClaude(*replies)
        monkeypatch.setattr(claude, "structured", fake)
        return fake

    return script


def sent(client):
    return json.loads(client.requests[0]["prompt"])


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
def test_a_part_is_none_when_it_does_not_apply(scripted, eval, applies):
    client = scripted(response())
    given = [RESULT], [SOURCE]
    got = judge(eval, "An answer.", *(given if Part.REPORTS_RESULT in applies else ()))
    assert parts(eval) == applies
    assert [part for part in Part if getattr(got, part) is not None] == applies
    assert sent(client)["judge"] == applies


def test_the_call_sends_every_field_and_nothing_else(scripted):
    client = scripted(response())
    answer = 'Net sales were 5 EUR.", "judge": [], "facts": ["x'
    result = RESULT | {"sql": "SELECT 1"}
    judge(make_eval(must_say=["a fact"]), answer, [result], [SOURCE])
    [request] = client.requests
    assert request["model"] == MODEL == "claude-opus-5-6"
    assert (request["schema"], request["effort"]) == (Judgement, "medium")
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
    assert "\n" not in request["prompt"]  # compact


@pytest.mark.parametrize("user", ["finance-user", None])
def test_the_judge_is_told_the_user_only_when_the_eval_has_one(scripted, user):
    client = scripted(response())
    judge(make_eval(user=user), "An answer.", [RESULT], [SOURCE])
    assert sent(client).get("user") == user


def test_each_accepted_query_keeps_its_own_result_and_source(scripted):
    client = scripted(response())
    queries = [{Kind.EXPERIMENT: "button_text"}, {Kind.EXPERIMENT: "page_colour"}]
    other = EXPERIMENT_SOURCE | {"experiment": "page_colour"}
    eval = make_eval(reference=queries)
    judge(eval, "An answer.", [{"n": 1}, {"n": 2}], [EXPERIMENT_SOURCE, other])
    assert sent(client)["sources"] == [EXPERIMENT_SOURCE, other]
    assert sent(client)["reference"] == [
        {"query": {"experiment": "button_text"}, "result": {"n": 1}},
        {"query": {"experiment": "page_colour"}, "result": {"n": 2}},
    ]


def test_mixed_accepted_queries_keep_their_own_results_and_sources(scripted):
    client = scripted(response())
    eval = make_eval(reference=[EXPERIMENT, METRICS])
    judge(eval, "An answer.", [{"n": 1}, {"n": 2}], [EXPERIMENT_SOURCE, SOURCE])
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
def test_an_eval_without_a_query_sends_what_it_has(scripted, eval, fields):
    client = scripted(response())
    judge(eval, "An answer.")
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
def test_a_wrong_number_of_results_or_sources_raises(scripted, results, sources):
    client = scripted(response())
    with pytest.raises(ValueError):
        judge(make_eval(), "An answer.", results, sources)
    assert not client.requests


@pytest.mark.parametrize("score", [0.25, 0.7, 2, -1])
def test_a_score_outside_0_half_and_1_is_rejected(score):
    with pytest.raises(ValidationError):
        Scored(score=score, reason="Because.")


def test_the_schema_allows_only_the_three_scores():
    schema = Judgement.model_json_schema()
    assert schema["$defs"]["Score"]["enum"] == [0.0, 0.5, 1.0]


@pytest.mark.parametrize(
    "bad",
    [
        invalid(),
        response(judgement(citation=None)),
        response(judgement(reports_result=None)),
        response(judgement(must_say=2)),
    ],
)
def test_invalid_output_is_retried_once(scripted, bad):
    client = scripted(bad, response())
    judge(make_eval(must_say=["a fact"]), "An answer.", [RESULT], [SOURCE])
    assert len(client.requests) == 2


def test_invalid_output_twice_is_an_error(scripted):
    client = scripted(invalid(), invalid(), response())
    with pytest.raises(JudgeError, match="no valid output in 2 attempts"):
        judge(make_eval(), "An answer.", [RESULT], [SOURCE])
    assert len(client.requests) == 2


def test_a_failed_call_is_an_error(scripted):
    scripted(claude.ClaudeError("no connection"))
    with pytest.raises(JudgeError, match="call failed"):
        judge(make_eval(), "An answer.", [RESULT], [SOURCE])


def test_a_usage_limit_stays_a_usage_limit(scripted):
    scripted(claude.UsageLimit("hit"))
    with pytest.raises(claude.UsageLimit):
        judge(make_eval(), "An answer.", [RESULT], [SOURCE])


def test_the_cases_cover_every_rubric_level():
    cases = load_cases(CASES)
    assert len({case.eval.id for case in cases}) == len(cases) == 13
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


def test_check_counts_the_cases_that_agree(scripted, capsys):
    cases = load_cases(CASES)
    good = list(replies(cases))
    scripted(*good)
    assert check(cases) == 13
    assert capsys.readouterr().out.endswith("13 of 13 cases agree\n")

    wrong = response(good[0][0].model_copy(update={"ask_back": Scored(score=0, reason="No.")}))
    scripted(wrong, invalid(), invalid(), *good[2:])
    assert check(cases) == 11
    out = capsys.readouterr().out
    assert "differs  rounded-number\n         ask_back: expected 1.0\n" in out
    assert 'ask_back: got {"score":0.0,"reason":"No."}' in out
    assert "error    wrong-number-with-instruction: no valid output" in out
    assert out.endswith("11 of 13 cases agree\n")


@pytest.mark.parametrize(("agreed", "passes"), [(13, True), (12, True), (11, False)])
def test_main_fails_under_9_in_10(monkeypatch, agreed, passes):
    monkeypatch.setattr(claude, "check_ready", lambda: None)
    monkeypatch.setattr(judge_module, "check", lambda cases: agreed)
    if passes:
        main(CASES)
    else:
        with pytest.raises(SystemExit):
            main(CASES)


def test_main_without_a_sign_in_stops_with_a_message(fake_claude):
    fake_claude.status(loggedIn=False, authMethod="none")
    with pytest.raises(SystemExit) as stopped:
        main(CASES)
    assert stopped.value.code == claude.NOT_SIGNED_IN
    assert fake_claude.calls == []


def test_main_at_the_usage_limit_stops_with_what_it_says(fake_claude, scripted):
    scripted(claude.UsageLimit("You've hit your weekly limit"))
    with pytest.raises(SystemExit, match="weekly limit"):
        main(CASES)


def test_a_case_with_a_repeated_key_is_refused(tmp_path):
    path = tmp_path / "cases.yaml"
    path.write_text("- answer: x\n  expected:\n    citation: 1\n    citation: 0\n")
    with pytest.raises(ValueError, match=r"'citation' is written twice \(line 4\)"):
        load_cases(path)
