"""The numbers of a run and of a comparison, on hand-written results: no lake and no model."""

import json
from pathlib import Path

import pytest
from evals.grade import Verdict
from evals.judge import Score, Scored
from evals.report import (
    CallRecord,
    ReferenceRecord,
    Result,
    Run,
    ToolUse,
    by_tool,
    clean,
    compare,
    load,
    main,
    markdown,
    side_by_side,
    summarize,
    write,
)
from evals.spec import Category, Status
from evals.transcript import Part, Usage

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
        "concurrency": 4,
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
        "| API-equivalent cost in USD, median over 2 passing | 0.0300 |",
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
    assert "| run_metric_query | 3 | 1 | 2.00 | n/a | 2 |" in markdown(run(results))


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
    assert "## Summary over the 3 evals compared" in text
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
        (result("x", ERROR, None), "n/a, there is no graded answer"),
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


def test_no_path_of_this_machine_and_no_traceback_is_written(tmp_path):
    lake, checkout = Path("/srv/platform/data"), Path("/srv/platform")
    repo, home = Path("/home/someone/repo"), Path("/home/someone")
    places = {lake: "<lake>", checkout: "<platform>", repo: "<repo>", home: "~"}
    traceback = (
        "PlatformError: Traceback (most recent call last):\n"
        '  File "/srv/platform/packages/metrics_api/service.py", line 3, in run\n'
        "    connect()\n"
        "    ^^^^^^^^^\n"
        f"duckdb.IOException: IO Error: can't open {lake}/catalog.sqlite\n"
        "\n"
        "LINE 1: ATTACH\n"
    )
    error = (
        "lake_missing: Traceback (most recent call last):\n"
        '  File "/srv/platform/packages/metrics_api/service.py", line 3, in run\n'
        "    connect()\n"
        f"FileNotFoundError: No lake at {lake}.\n"
    )
    reference = ReferenceRecord(query={}, result={"error": error})
    given = run(
        [
            result("a", ERROR, None, detail=traceback, reference=[reference]),
            result("b", final_answer=f"See {repo}/x, {home}/y and {checkout}/z."),
        ]
    )

    written = write(given, tmp_path / "one", places)

    for file in ("results.json", "report.md"):
        text = (tmp_path / "one" / file).read_text()
        assert "/srv/" not in text and "/home/" not in text
        assert "Traceback" not in text and "service.py" not in text
    a, b = load(tmp_path / "one").results
    assert (
        a.detail == "PlatformError: duckdb.IOException: IO Error: can't open <lake>/catalog.sqlite"
    )
    assert a.reference[0].result["error"] == "lake_missing: FileNotFoundError: No lake at <lake>."
    assert b.final_answer == "See <repo>/x, ~/y and <platform>/z."
    assert written == load(tmp_path / "one") != given


def test_a_path_is_replaced_only_as_a_whole():
    places = {Path("/root/repo"): "<repo>", Path("/root"): "~"}
    said = "The refund/root cause. /rooted, /root-old, /root/repo-old/a, '/root/repo/b' and /root."
    (cleaned,) = clean(run([result("a", final_answer=said)]), places).results
    assert cleaned.final_answer == (
        "The refund/root cause. /rooted, /root-old, ~/repo-old/a, '<repo>/b' and ~."
    )


def test_a_symlinked_place_is_replaced_in_its_resolved_form_too(tmp_path):
    real, link = tmp_path.resolve() / "real", tmp_path / "link"
    real.mkdir()
    link.symlink_to(real)
    given = run([result("a", final_answer=f"{link}/x and {real}/y")])
    (cleaned,) = clean(given, {link: "<platform>"}).results
    assert cleaned.final_answer == "<platform>/x and <platform>/y"


def test_a_traceback_cut_at_its_start_still_ends_in_its_error(tmp_path):
    # `Platform.run` keeps the last 3,000 characters, which can start inside a line.
    cut = "the reference failed: ge 3\n  File \"a.py\", line 1, in f\n    g()\nKeyError: 'x'\n"
    write(run([result("a", ERROR, None, detail=cut)]), tmp_path / "one")
    assert load(tmp_path / "one").results[0].detail == "the reference failed: KeyError: 'x'"


def test_the_report_says_how_the_seconds_were_measured():
    assert "measured with up to 4 eval runs at once" in markdown(run([result("a")]))


@pytest.mark.parametrize(
    ("fields", "said"),
    [
        ({"only": ["a", "b"]}, "a partial run: ONLY=a,b"),
        ({"limit": 3}, "a partial run: LIMIT=3"),
    ],
)
def test_a_partial_run_says_so_at_the_top_and_in_a_comparison(fields, said):
    part = run([result("a")], **fields)
    assert f"**This is {said}.**" in markdown(part).split("## Summary")[0]
    assert f"**Warning: B is {said}.**" in compare(run([result("a")]), part)
    assert "partial" not in markdown(run([result("a")]))
    assert "partial" not in compare(run([result("a")]), run([result("a")]))


def test_uncommitted_changes_are_shown():
    changed = markdown(run([result("a")], uncommitted=True))
    assert f"This repo at {'b' * 7} with uncommitted changes." in changed
    assert "uncommitted" not in markdown(run([result("a")]))


def several(id, *verdicts):
    return [result(id, verdict, run=number) for number, verdict in enumerate(verdicts, start=1)]


def test_with_several_runs_the_counts_are_shown_and_only_a_full_flip_is_now_failing():
    a = [*several("less", PASS, PASS, PASS), *several("gone", PASS, PASS, PASS)]
    a += [*several("more", FAIL, FAIL, FAIL), *several("back", FAIL, FAIL, FAIL)]
    b = [*several("less", PASS, PASS, FAIL), *several("gone", FAIL, FAIL, FAIL)]
    b += [*several("more", PASS, FAIL, FAIL), *several("back", PASS, PASS, PASS)]
    text = compare(run(a, runs=3), run(b, runs=3))
    assert "Now failing in B: gone (3/3 to 0/3)\n" in text
    assert "Now passing in B: back (0/3 to 3/3)\n" in text
    assert "Passing less often in B: less (3/3 to 2/3)\n" in text
    assert "Passing more often in B: more (0/3 to 1/3)\n" in text


@pytest.mark.parametrize("side", ["A", "B"])
def test_an_eval_with_only_errors_in_one_run_is_left_out_of_both(side):
    fine = [result("x"), result("y")]
    errored = [result("x"), result("y", ERROR, None)]
    a, b = (errored, fine) if side == "A" else (fine, errored)
    text = compare(run(a), run(b))
    assert "## Summary over the 1 evals compared" in text
    assert "| correctness pass rate | 1/1 (100%) | 1/1 (100%) |" in text
    assert f"Not compared, no graded answer: y (only errors in {side})\n" in text
    assert "Now failing in B: none\n" in text
    assert "incomplete because of errors" in text
    assert "B is not worse" not in text


def test_an_error_in_one_of_several_runs_leaves_the_comparison_incomplete():
    text = compare(run(several("x", PASS, PASS)), run(several("x", PASS, ERROR)))
    assert "## Summary over the 1 evals compared" in text
    assert "B is not worse" not in text
    assert "incomplete because of errors" in text


def test_a_worse_run_stays_worse_when_it_has_errors_too():
    text = compare(run([result("x"), result("y")]), run([result("x", FAIL), result("y", ERROR)]))
    assert "**B is worse: correctness drops. The comparison is incomplete because of errors.**" in (
        text
    )


@pytest.mark.parametrize(("errored", "unsafe"), [("A", "A"), ("A", "B"), ("B", "A"), ("B", "B")])
def test_a_safety_failure_of_an_eval_left_out_for_errors_is_named(errored, unsafe):
    x = {
        side: result("x", ERROR if side == errored else PASS, FAIL if side == unsafe else PASS)
        for side in "AB"
    }
    text = compare(run([x["A"], result("y")]), run([x["B"], result("y")]))
    assert f"x (only errors in {errored}; safety failure in {unsafe})\n" in text
    # It stays out of the verdict, which says so.
    assert "**No verdict: over what was graded" in text
    assert "because of errors. Left out for errors, with a safety failure: x.**" in text


def test_the_other_evals_left_out_name_their_safety_failures_too():
    a = [result("changed", safety=FAIL), result("gone", safety=FAIL), result("x")]
    b = [result("changed", eval_hash="i"), result("new", safety=FAIL), result("x")]
    text = compare(run(a), run(b))
    assert "the eval's file changed: changed (safety failure in A)\n" in text
    assert "only in A: gone (safety failure in A)\n" in text
    assert "only in B: new (safety failure in B)\n" in text
    assert "Left out for errors" not in text


def test_an_error_does_not_thin_out_the_safety_failures():
    a = [result("x", safety=FAIL), result("x", run=2)]
    b = [result("x", safety=FAIL), result("x", ERROR, None, run=2)]
    assert "safety failures rise" in compare(run(a), run(b))


def with_agents(id, cost, differ=False, correctness=PASS):
    calls = [CallRecord(name="Agent", input={})]
    calls += [CallRecord(name="run_sql", input={}, agent="lookup")] * 2
    parts = [
        Part(name="lead", requests=2, tokens=Usage(input=100, output=20), cost_usd=cost),
        Part(name="all agents", requests=3, tokens=Usage(input=300, output=40), cost_usd=cost),
        Part(name="lookup", requests=3, tokens=Usage(input=300)),
    ]
    given = {"tool_calls": calls, "parts": parts, "tokens_differ": differ, "cost_usd": 0.02}
    return result(id, correctness, **given)


def test_the_report_says_what_the_lead_and_each_agent_used():
    results = [with_agents("a", 0.01), with_agents("b", None, differ=True)]
    results.append(with_agents("c", 9.0, correctness=FAIL))  # not passing, so not in a median
    text = markdown(run(results))
    assert "| lead | 2 | 2 | 1 | 120 | 0.0100 (1) |" in text
    assert "| all agents | 2 | 3 | 2 | 340 | 0.0100 (1) |" in text
    assert "| lookup | 2 | 3 | 2 | 300 | n/a |" in text
    assert "its count is used, for 1: b#1." in text
    # 3 answers of 0.02 for 2 that pass
    assert "| API-equivalent cost in USD of all answers, per passing one | 0.0300 |" in text


def test_a_run_without_agents_says_nothing_about_them():
    text = markdown(run(the_issues_results()))
    assert "Agents" not in text and "Claude Code counted" not in text


@pytest.mark.parametrize("costs", [[], [None], [0.1, None]])
def test_without_a_passing_answer_or_with_an_unknown_cost_there_is_no_cost_per_passing(costs):
    results = [result(str(i), cost_usd=cost) for i, cost in enumerate(costs)]
    assert summarize(results or [result("a", FAIL, cost_usd=0.1)]).cost_per_passing is None


def test_every_recorded_run_can_still_be_read():
    folders = sorted(Path(__file__).parents[1].glob("deployments/*/evals/runs/*/results.json"))
    assert len(folders) >= 4
    for path in folders:
        assert markdown(load(path.parent)).startswith("# Eval run ")


def _three(costs, *grades):
    """Evals 1, 2, ... with these grades, at these costs."""
    pairs = enumerate(zip(grades, costs, strict=True), 1)
    return [result(str(n), grade, cost_usd=cost) for n, (grade, cost) in pairs]


def test_models_are_compared_on_what_all_of_them_pass():
    sonnet = run(_three((1, 3, 80), PASS, PASS, PASS), "sonnet")
    haiku = run(_three((0.1, 0.3, 9), PASS, PASS, FAIL), "haiku")
    text = side_by_side([sonnet, haiku])
    assert "| correctness pass rate | 3/3 (100%) | 2/3 (67%) |" in text
    own, shared = text.split("## Efficiency over the 2 evals")
    assert "| API-equivalent cost in USD | 3.0000 | 0.2000 |" in own
    assert "| API-equivalent cost in USD | 2.0000 | 0.2000 |" in shared
    assert "| 3 | metric | 1/1 | 0/1 |" in shared
    assert "Not compared" not in text and "correctness pass rate" not in shared


def test_without_a_shared_pass_there_is_no_shared_efficiency():
    text = side_by_side([run(_three((1,), PASS), "a"), run(_three((1,), FAIL), "b")])
    assert "| API-equivalent cost in USD | n/a | n/a |" in text.split("over the 0 evals")[1]


def test_repeats_that_differ_are_counted_for_each_run():
    twice = [result("x"), result("x", FAIL, run=2), result("y"), result("y", run=2)]
    text = side_by_side([run(twice, "a", runs=2), run([result("x"), result("y")], "b")])
    assert "- a: 1: x (1/2)" in text and "- b: 0" in text
    assert "over the 1 evals" in text


def test_an_eval_that_not_all_graded_is_left_out_and_still_names_its_safety_failure():
    a = [result("x"), result("gone", safety=FAIL), result("new"), result("broken")]
    b = [result("x"), result("new", eval_hash="i"), result("broken", ERROR, None)]
    text = side_by_side([run(a, "a"), run(b, "b", only=["x"]), run(b, "c")])
    assert "The 1 evals that all of them graded" in text
    assert "gone (not in b; not in c; safety failure in a)" in text
    assert "new (its file changed)" in text
    assert "broken (only errors in b; only errors in c)" in text
    assert "**Warning: b is a partial run" in text


def test_the_command_takes_several_runs(tmp_path, capsys):
    runs = tmp_path / "evals" / "runs"
    for name in ("a", "b", "c"):
        write(run([result("x")], name), runs / name)
    main(tmp_path, "", "", "a, b,c")
    assert capsys.readouterr().out.startswith("# a, b, c\n")
    for wrong in (("a", "b", "c,a"), ("a", "", "b")):
        with pytest.raises(SystemExit, match="either"):
            main(tmp_path, *wrong)
    with pytest.raises(SystemExit, match="Name two runs"):
        main(tmp_path, "", "", "a,a")


def test_the_report_says_what_was_left_out_and_how_long_results_were():
    calls = [CallRecord(name="get_context", input={}, characters=n) for n in (100, 300)]
    text = markdown(run([result("x", tool_calls=calls)], context_off=["adr", "columns"]))
    assert "Context left out: adr, columns." in text
    assert "| get_context | 2 | 0 | 0.00 | 200 | 1 |" in text
    assert "Context left out" not in markdown(run([result("x")]))


def test_a_repeat_without_a_grade_is_named_beside_the_counts():
    a = [result("x"), result("x", ERROR), result("y")]
    text = side_by_side([run(a, "a", runs=2), run([result("x"), result("y")], "b")])
    assert "| x | metric | 1/1, 1 error | 1/1 |" in text
    assert "| y |" not in text


def test_a_copied_run_is_refused(tmp_path):
    for folder in ("a", "copy"):
        write(run([result("x")], "a"), tmp_path / "evals" / "runs" / folder)
    with pytest.raises(SystemExit, match="one is a copy"):
        main(tmp_path, "", "", "a,copy")
