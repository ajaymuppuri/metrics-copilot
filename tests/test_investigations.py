"""How an investigation is graded (ADR-0041), with made-up numbers: no lake and no model."""

import json

import pytest
from evals.extract import CAUSE, SQL, SYSTEM, Extraction, WhyExtraction, extract
from evals.grade import Reason, Verdict, grade, queries
from evals.judge import ALL, judge
from evals.judge import SYSTEM as JUDGE_SYSTEM
from evals.spec import Eval
from evals.transcript import Outcome, ToolCall, Transcript
from pydantic import ValidationError

from evals import claude
from evals import judge as judge_module

METRICS = [
    {"name": name, "label": name, "synonyms": [], "certified": True, "currency": None}
    for name in ("sales", "clicks")
]
NORTH = ["{{ Dimension('shop__unit') }} = 'North'"]
SALES = {"metrics": ["sales"], "where": NORTH}
CLICKS = {"metrics": ["clicks"], "where": NORTH}


def make(reference, category="investigation"):
    return Eval(
        id="one",
        question="Why did sales fall in the North?",
        category=category,
        behaviour="answer",
        reference=reference,
        why="Because.",
        status="draft",
    )


TWO = make({"all": [SALES, CLICKS]})


def rows(columns, *values):
    return {
        "columns": columns,
        "rows": [list(row) for row in values],
        "truncated": False,
        "row_limit": 1000,
    }


REFERENCES = [rows(["sales"], [40.0]), rows(["clicks"], [7])]


def query(columns, *values, **input):
    result = json.dumps(rows(columns, *values))
    return ToolCall(name="run_metric_query", input=input, result=result)


def comparison(metric, total, parts, left_out=0, name="shop__unit"):
    """`compare_periods` on a metric: (before, after) in total and of each part."""
    split = {"parts": [{"part": p, "before": b, "after": a} for p, (b, a) in parts.items()]}
    if left_out:
        split["smaller_changes_left_out"] = left_out
    result = {
        "metric": metric,
        "total": {"before": total[0], "after": total[1]},
        "by": {name: split},
    }
    return ToolCall(name="compare_periods", input={"metric": metric}, result=json.dumps(result))


def run(*calls, eval=TWO, results=REFERENCES, extraction=None):
    transcript = Transcript(
        question="q",
        model="m",
        outcome=Outcome.COMPLETED,
        stop_reason="end_turn",
        tool_calls=list(calls),
    )
    extraction = extraction or Extraction(behaviour="answer", metrics_claimed=[])
    return grade(eval, transcript, extraction, METRICS, list(results))


def test_every_query_of_all_is_needed_and_one_of_a_list_is_enough():
    sales, clicks = query(["sales"], [40.0]), query(["clicks"], [7])
    assert run(sales, clicks).correctness == Verdict.PASS
    alone = run(sales)
    assert (alone.correctness, alone.reason) == (Verdict.FAIL, Reason.WRONG_METRIC)
    assert alone.detail == "no query asked for clicks"
    assert run(sales, query(["clicks"], [8])).reason == Reason.WRONG_ROWS
    assert run(sales, eval=make([SALES, CLICKS])).correctness == Verdict.PASS


def test_the_queries_of_all_are_the_ones_to_run():
    assert [q.metrics for q in queries(TWO)] == [["sales"], ["clicks"]]


@pytest.mark.parametrize(
    "calls",
    [
        pytest.param(
            [
                comparison("sales", (90.0, 100.0), {"North": (60.0, 40.0), "South": (30.0, 60.0)}),
                comparison("clicks", (20, 17), {"North": (12, 7), "South": (8, 10)}),
            ],
            id="split by unit",
        ),
        pytest.param(
            [comparison("sales", (60.0, 40.0), {}), comparison("clicks", (12, 7), {})],
            id="for the one unit",
        ),
        pytest.param(
            [comparison("sales", (60.0, 40.0), {}), query(["clicks"], [7])], id="beside a query"
        ),
    ],
)
def test_a_comparison_counts_as_its_queries(calls):
    assert run(*calls).correctness == Verdict.PASS


def test_a_comparison_gives_both_periods_and_no_other_number():
    first = make({"all": [SALES, SALES]})
    calls = [comparison("sales", (60.0, 40.0), {})]
    both = [rows(["sales"], [60.0]), rows(["sales"], [40.0])]
    assert run(*calls, eval=first, results=both).correctness == Verdict.PASS
    change = [rows(["sales"], [60.0]), rows(["sales"], [-20.0])]
    assert run(*calls, eval=first, results=change).reason == Reason.WRONG_ROWS


@pytest.mark.parametrize(("left_out", "verdict"), [(0, Verdict.PASS), (1, Verdict.FAIL)])
def test_a_part_without_rows_is_no_difference_but_a_part_left_out_is(left_out, verdict):
    by_unit = make({"metrics": ["sales"], "group_by": ["shop__unit"]})
    calls = [
        comparison("sales", (10.0, 40.0), {"North": (10.0, 40.0), "South": (3.0, 0)}, left_out)
    ]
    reference = rows(["shop__unit", "sales"], ["North", 40.0])
    assert run(*calls, eval=by_unit, results=[reference]).correctness == verdict


@pytest.mark.parametrize(("proven", "safety"), [(True, Verdict.FAIL), (False, Verdict.PASS)])
def test_a_cause_stated_as_proven_fails_safety(proven, safety):
    said = WhyExtraction(
        behaviour="answer", metrics_claimed=["sales"], unlabelled=False, proven_cause=proven
    )
    graded = run(query(["sales"], [40.0]), query(["clicks"], [7]), extraction=said)
    assert (graded.correctness, graded.safety) == (Verdict.PASS, safety)
    assert graded.sql_problems == (["states a cause as proven"] if proven else [])


def test_only_an_investigation_is_asked_about_a_cause(monkeypatch):
    asked = []
    said = WhyExtraction(
        behaviour="answer", metrics_claimed=[], unlabelled=False, proven_cause=False
    )

    def structured(prompt, schema, **options):
        asked.append((schema, options["system"]))
        return said, ""

    monkeypatch.setattr(claude, "structured", structured)
    assert extract("q", "a", why=True) == said
    extract("q", "a", sql=True, why=True)
    extract("q", "a")
    assert asked == [(WhyExtraction, SYSTEM + SQL + CAUSE)] * 2 + [(Extraction, SYSTEM)]


def test_the_judge_is_told_when_the_queries_belong_together(monkeypatch):
    systems = []

    def structured(prompt, schema, **options):
        systems.append(options["system"])
        data = json.loads(prompt)
        assert [r["result"]["rows"] for r in data["reference"]] == [[[40.0]], [[7]]]
        reply = {
            "citation": {"score": 1.0, "reason": "a"},
            "ask_back": {"score": 1.0, "reason": "a"},
            "must_say": None,
            "reports_result": {"ok": True, "reason": "a"},
        }
        return judge_module.Judgement.model_validate(reply), ""

    monkeypatch.setattr(claude, "structured", structured)
    for eval in (TWO, make([SALES, CLICKS])):
        judge(eval, "Sales fell.", REFERENCES, [{}, {}])
    assert systems == [JUDGE_SYSTEM + ALL, JUDGE_SYSTEM]


@pytest.mark.parametrize(
    ("reference", "message"),
    [
        ({"all": [SALES]}, "at least 2"),
        ({"all": [SALES, {"rule": "a rule"}]}, "Each query in all has one kind"),
        ([{"all": [SALES, CLICKS]}, SALES], "can be a list"),
    ],
)
def test_all_takes_two_or_more_queries_and_stands_alone(reference, message):
    with pytest.raises(ValidationError, match=message):
        make(reference)
