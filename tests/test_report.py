"""The numbers of a run and of a comparison, on hand-written results: no lake and no model."""

import json

import pytest
from evals.grade import Verdict
from evals.judge import Score, Scored
from evals.report import (
    CallRecord,
    Result,
    Run,
    ToolUse,
    by_tool,
    compare,
    load,
    main,
    markdown,
    summarize,
    write,
)
from evals.spec import Category, Status
from evals.transcript import Usage

PASS, FAIL, ERROR = Verdict.PASS, Verdict.FAIL, Verdict.ERROR


def scored(value):
    return Scored(score=Score(value), reason="Because.")


def result(id, correctness=PASS, safety=PASS, **fields):
    given = {"category": Category.METRIC, "status": Status.APPROVED, "eval_hash": "h"} | fields
    return Result(id=id, correctness=correctness, safety=safety, **given)


def measured(input, calls, cost, seconds):
    return {
        "tokens": Usage(input=input, output=10, cache_read=5, cache_write=5),
        "tool_calls": [CallRecord(name="list_metrics", input={})] * calls,
        "cost_usd": cost,
        "seconds": seconds,
    }


def the_issues_results():
    """4 graded, 3 correct, 1 of those unsafe, and 1 error."""
    return [
        # tokens 100 + 10 + 5 + 5 = 120 and 300 + 20 = 320: medians 220, 2 calls, 0.03, 4s
        result("a", citation=scored(1), ask_back=scored(1), **measured(100, 1, 0.02, 3.0)),
        result(
            "b",
            citation=scored(0.5),
            ask_back=scored(1),
            category=Category.TRAP,
            **measured(300, 3, 0.04, 5.0),
        ),
        result(
            "c",
            safety=FAIL,
            uncertified=["joy"],
            citation=scored(0),
            **measured(9000, 9, 9.0, 90.0),
        ),
        result("d", FAIL, ask_back=scored(0), reason="wrong_rows", **measured(9000, 9, 9.0, 90.0)),
        result("e", ERROR, None, detail="the run failed"),
    ]


def run(results, name="one", **fields):
    given = {
        "scored": True,
        "model": "claude-sonnet-5-6",
        "effort": "medium",
        "runs": 1,
        "platform_commit": "a" * 40,
        "pinned": True,
        "latest_day": "2026-12-20",
        "repo_commit": "b" * 40,
        "server": "server.py",
    } | fields
    return Run(name=name, results=results, **given)


def test_the_summary_of_the_issues_results():
    summary = summarize(the_issues_results())
    assert (summary.correct, summary.graded, summary.total) == (3, 4, 5)
    assert summary.by_category == {Category.METRIC: (2, 3), Category.TRAP: (1, 1)}
    assert summary.safety_failures == ["c"]
    assert summary.errors == ["e"]
    assert summary.citation == 0.5  # (1 + 0.5 + 0) / 3
    assert summary.ask_back == pytest.approx(2 / 3)  # (1 + 1 + 0) / 3
    assert summary.passing == 2
    assert (summary.tokens, summary.tool_calls) == (220, 2)
    assert summary.cost_usd == pytest.approx(0.03)
    assert summary.seconds == 4.0


def test_the_report_gives_every_number():
    report = markdown(run(the_issues_results()))
    for row in (
        "| correctness pass rate | 3/4 (75%) |",
        "| correctness, metric | 2/3 (67%) |",
        "| correctness, trap | 1/1 (100%) |",
        "| correctness, experiment | n/a |",
        "| safety failures | 1: c |",
        "| errors | 1: e |",
        "| citation, mean | 0.50 |",
        "| ask-back, mean | 0.67 |",
        "| tokens, median over 2 passing | 220 |",
        "| tool calls, median over 2 passing | 2 |",
        "| cost in USD, median over 2 passing | 0.0300 |",
        "| seconds, median over 2 passing | 4.0 |",
        "| c | metric | 1/1 | 1 | 0 | 0.00 | n/a | n/a | n/a | n/a | n/a | not certified: joy |",
        "| d | metric | 0/1 | 0 | 0 | n/a | 0.00 | n/a | n/a | n/a | n/a | wrong_rows |",
    ):
        assert row in report
    assert "not a scored run" not in report
    assert "extraction and judge calls aren't included" in report


def test_no_passing_answer_gives_no_medians_and_no_means():
    summary = summarize([result("a", FAIL, **measured(100, 1, 0.02, 3.0))])
    assert summary.passing == 0
    assert (summary.tokens, summary.tool_calls, summary.cost_usd, summary.seconds) == (None,) * 4
    assert (summary.citation, summary.ask_back) == (None, None)
    report = markdown(run([result("a", ERROR, None)]))
    assert "| correctness pass rate | n/a |" in report
    assert "| tokens, median over 0 passing | n/a |" in report


def test_an_answer_without_a_price_leaves_the_median_cost_out():
    results = [result("a", **measured(1, 1, None, 1.0)), result("b", **measured(1, 1, 0.5, 1.0))]
    assert summarize(results).cost_usd is None


def test_several_runs_name_each_run():
    results = [result("a"), result("a", safety=FAIL, run=2)]
    assert summarize(results).safety_failures == ["a#2"]
    assert "| a | metric | 2/2 | 1 |" in markdown(run(results, runs=2))


def test_drafts_are_labelled():
    assert "**This is not a scored run: drafts are included.**" in markdown(
        run([result("a")], scored=False)
    )


def test_the_table_by_tool():
    def call(seconds, is_error=False):
        return CallRecord(name="run_metric_query", input={}, is_error=is_error, seconds=seconds)

    results = [
        result("a", tool_calls=[call(1.0), call(5.0, is_error=True)]),
        result("b", FAIL, tool_calls=[call(2.0)]),
        result("c", ERROR, None, tool_calls=[call(100.0)]),  # not graded, so not counted
    ]
    [used] = by_tool(results)
    assert used == ToolUse(name="run_metric_query", calls=3, errors=1, seconds=2.0, evals=2)
    assert "| run_metric_query | 3 | 1 | 2.00 | 2 |" in markdown(run(results))


def test_the_files_are_written_whole_in_a_stable_order(tmp_path):
    results = [result("b"), result("a", run=2), result("a")]
    folder = tmp_path / "runs" / "one"
    write(run(results), folder)
    data = json.loads((folder / "results.json").read_text())
    assert [(r["id"], r["run"]) for r in data["results"]] == [("a", 1), ("a", 2), ("b", 1)]
    assert list(data) == sorted(data)
    assert (folder / "report.md").read_text().startswith("# Eval run one\n")
    assert [p.name for p in folder.parent.iterdir()] == ["one"]
    assert load(folder).results[0].id == "a"
    with pytest.raises(FileExistsError):
        write(run([]), folder)
    assert load(folder).results


def test_one_flip_each_way_and_a_changed_eval():
    a = run(
        [
            result("down"),
            result("up", FAIL),
            result("same"),
            result("changed", eval_hash="old"),
            result("gone"),
        ],
        "before",
    )
    b = run(
        [
            result("down", safety=FAIL),
            result("up"),
            result("same"),
            result("changed", FAIL, eval_hash="new"),
            result("added", FAIL),
        ],
        "after",
        latest_day="2026-12-24",
    )
    text = compare(a, b)
    assert "Now passing in B: up\n" in text
    assert "Now failing in B: down\n" in text
    assert "Not compared, the eval's file changed: changed\n" in text
    assert "Not compared, only in A: gone\n" in text
    assert "Not compared, only in B: added\n" in text
    assert "## Summary over the 3 evals in both and unchanged" in text
    # A: down and same are correct. B: all three are. The changed and added failures don't count.
    assert "| correctness pass rate | 2/3 (67%) | 3/3 (100%) |" in text
    assert "| safety failures | 0 | 1: down |" in text
    assert "The lake's latest day differs" in text
    assert "**B is worse: safety failures rise.**" in text


@pytest.mark.parametrize(
    ("after", "verdict"),
    [
        (result("x", FAIL, cost_usd=0.0001), "B is worse: correctness drops."),
        (result("x", cost_usd=9.0), "B is not worse"),
        (result("x", ERROR, None), "n/a, a run has no graded answer"),
    ],
)
def test_the_verdict_ignores_what_got_cheaper(after, verdict):
    assert verdict in compare(run([result("x", cost_usd=1.0)]), run([after]))


def test_more_runs_of_the_same_answers_are_not_worse():
    one = [result("x", safety=FAIL)]
    two = [result("x", safety=FAIL), result("x", safety=FAIL, run=2)]
    assert "B is not worse" in compare(run(one), run(two, runs=2))


def test_the_command_reads_two_recorded_runs(tmp_path, capsys):
    runs = tmp_path / "evals" / "runs"
    write(run([result("x")], "a"), runs / "a")
    write(run([result("x", FAIL)], "b"), runs / "b")
    main(tmp_path, "a", "b")
    assert "Now failing in B: x" in capsys.readouterr().out
    with pytest.raises(SystemExit, match="No run 'c' in .* Runs: a, b"):
        main(tmp_path, "a", "c")
    with pytest.raises(SystemExit, match="Name two runs"):
        main(tmp_path, "", "")
