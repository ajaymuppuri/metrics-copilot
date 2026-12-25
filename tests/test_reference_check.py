"""What the lake can't show, such as experiment visitors: hand-written results, no lake."""

import pytest
from evals.reference_check import check
from evals.spec import Eval

from evals import reference


@pytest.mark.parametrize(
    ("variants", "failure"),
    [
        (["control", "try_it_free"], None),
        (["control"], "the reference has visitors in one variant only: control"),
        ([], "the reference has no visitors"),
    ],
)
def test_an_experiment_needs_visitors_in_two_variants(monkeypatch, variants, failure):
    result = {"variants": [{"variant": name} for name in variants]}
    monkeypatch.setattr(reference, "run", lambda platform, queries: ([], [result]))
    eval = Eval(
        id="one",
        question="Who is winning?",
        category="experiment",
        behaviour="answer",
        reference={"experiment": "button"},
        why="Because.",
        status="draft",
    )

    report = check(None, [eval])

    assert report.failed == ({"one": failure} if failure else {})
    assert report.passed == ([] if failure else ["one"])


def test_each_of_mixed_accepted_queries_is_checked_by_its_own_kind(monkeypatch):
    experiment = {"variants": [{"variant": "control"}]}
    metrics = {"columns": ["rate"], "rows": [], "truncated": False, "row_limit": 1000}
    monkeypatch.setattr(reference, "run", lambda platform, queries: ([], [experiment, metrics]))
    eval = Eval(
        id="one",
        question="Who is winning?",
        category="experiment",
        behaviour="answer",
        reference=[{"experiment": "button"}, {"metrics": ["rate"]}],
        why="Because.",
        status="draft",
    )

    report = check(None, [eval])

    assert report.failed == {
        "one": "query 1: the reference has visitors in one variant only: control; "
        "query 2: the reference returns no rows or only nulls for rate"
    }
