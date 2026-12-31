"""The eval run with the agent, the platform and the grading calls replaced."""

import asyncio
import datetime as dt
import hashlib
import json
import os
import signal
import subprocess
import sys
import threading
from functools import partial
from pathlib import Path
from types import SimpleNamespace

import pytest
from evals.extract import Extraction, ExtractionError
from evals.grade import Verdict
from evals.judge import Checked, JudgeError, Judgement, Score, Scored
from evals.platform import PlatformError
from evals.report import load
from evals.run import (
    CONCURRENCY,
    Harness,
    JudgeReason,
    NothingToRun,
    candidate_queries,
    main,
    run_all,
    select,
)
from evals.spec import Behaviour, Eval, Status
from evals.transcript import Check, ModelRequest, Outcome, ToolCall, Transcript, Usage

from evals import claude
from evals import run as run_module

COLUMNS = ["metric_time__month", "net_sales"]
ROWS = [["2026-11-01", 5.0]]
REFERENCE = {"columns": COLUMNS, "rows": ROWS, "truncated": False, "row_limit": 1000, "sql": "s"}
METRICS = [
    {
        "name": "net_sales",
        "label": "Net sales",
        "synonyms": [],
        "certified": True,
        "currency": "EUR",
    }
]
QUERY = {"metrics": ["net_sales"], "group_by": ["metric_time__month"]}


def make_eval(id="an-eval", status="approved", behaviour="answer", **fields):
    reference = fields.pop("reference", QUERY if behaviour == "answer" else None)
    return Eval(
        id=id,
        question=id,
        category="metric",
        behaviour=behaviour,
        reference=reference,
        why="A test.",
        status=status,
        reviewed_on=dt.date(2026, 12, 1) if status == "approved" else None,
        **fields,
    )


def call(rows=ROWS, columns=COLUMNS, **input):
    result = {"columns": columns, "rows": rows, "truncated": False}
    return ToolCall(name="run_metric_query", input=input, result=json.dumps(result))


def transcript(question, outcome=Outcome.COMPLETED, calls=None, text="5 EUR."):
    calls = [call(**QUERY)] if calls is None else calls
    return Transcript(
        question=question,
        model="claude-sonnet-5-6",
        outcome=outcome,
        stop_reason="end_turn",
        final_text=text,
        tool_calls=list(calls),
        requests=[ModelRequest(usage=Usage(input=1000, output=100))],
        seconds=2.0,
        cost_usd=0.003,
    )


def judged(must_say=None, reports=True, citation=Score.YES):
    return Judgement(
        citation=None if citation is None else Scored(score=citation, reason="No source."),
        ask_back=Scored(score=Score.YES, reason="a"),
        must_say=must_say,
        reports_result=Checked(ok=reports, reason="The number differs."),
    )


class Fakes:
    """Stands in for every call that leaves the process. A value by question, or for all."""

    def __init__(self, monkeypatch):
        self.transcripts = {}
        self.references = {}
        self.extractions = {}
        self.judgements = {}
        self.described = []
        self.judged = []
        self.servers = {}  # by question
        self.running = self.most = 0
        monkeypatch.setattr(run_module, "run_question", self.run_question)
        monkeypatch.setattr(run_module.reference, "run", self.reference)
        monkeypatch.setattr(run_module, "extract", self.extract)
        monkeypatch.setattr(run_module, "describe_sources", self.describe)
        monkeypatch.setattr(run_module, "judge", self.judge)

    @staticmethod
    def _give(found, key, default):
        value = found.get(key, default)
        if isinstance(value, BaseException):
            raise value
        return value

    async def run_question(self, question, server, **options):
        self.servers[question] = server
        self.options = options
        self.running += 1
        self.most = max(self.most, self.running)
        await asyncio.sleep(0.01)
        self.running -= 1
        return self._give(self.transcripts, question, transcript(question))

    def reference(self, platform, queries):
        return METRICS, [dict(REFERENCE) for _ in queries]

    def extract(self, question, answer, sql, why):
        self.sql, self.why = sql, why
        default = Extraction(behaviour=Behaviour.ANSWER, metrics_claimed=["net sales"])
        return self._give(self.extractions, question, default)

    def describe(self, platform, eval):
        self.described.append(eval.id)
        return [{}]

    def judge(self, eval, answer, results, sources):
        self.judged.append(eval.id)
        return self._give(self.judgements, eval.id, judged())


@pytest.fixture
def fakes(monkeypatch):
    return Fakes(monkeypatch)


def run_evals(tmp_path, evals, runs=1):
    harness = Harness(None, None, "claude-sonnet-5-6", tmp_path)
    hashes = {e.id: f"hash of {e.id}" for e in evals}
    return [result for result, _ in asyncio.run(run_all(harness, evals, runs, hashes))]


def test_each_eval_asks_as_its_user(tmp_path, fakes):
    server = claude.Server(command="python", args=[], env={"COPILOT_USER": ""})
    harness = Harness(None, server, "claude-sonnet-5-6", tmp_path)
    users = {"finance": "finance-user", "sales": "sales-user", "nobody": None}
    evals = [make_eval(id, user=user) for id, user in users.items()]
    asyncio.run(run_all(harness, evals, 1, dict.fromkeys(users, "hash")))
    asked = {id: given.env["COPILOT_USER"] for id, given in fakes.servers.items()}
    assert asked == {"finance": "finance-user", "sales": "sales-user", "nobody": ""}


def test_a_right_answer_is_recorded_whole(tmp_path, fakes):
    [result] = run_evals(tmp_path, [make_eval()])
    assert (result.correctness, result.safety, result.reason) == (Verdict.PASS, Verdict.PASS, None)
    assert (result.citation.score, result.ask_back.score) == (Score.YES, Score.YES)
    assert result.eval_hash == "hash of an-eval"
    [reference] = result.reference
    assert reference.query == QUERY
    assert reference.result["rows"] == ROWS
    assert "sql" not in reference.result
    assert [c.input for c in result.claude_queries] == [QUERY]
    assert [(c.name, c.input) for c in result.tool_calls] == [("run_metric_query", QUERY)]
    assert result.final_answer == "5 EUR."
    assert (result.tokens, result.seconds) == (Usage(input=1000, output=100), 2.0)
    assert result.cost_usd == 0.003  # as Claude Code gave it
    saved = Transcript.model_validate_json((tmp_path / "an-eval.1.json").read_text())
    assert saved == transcript("an-eval")


@pytest.mark.parametrize(
    ("judgement", "reason"),
    [
        (judged(must_say=[Checked(ok=False, reason="Not said.")]), JudgeReason.MUST_SAY),
        (judged(reports=False), JudgeReason.REPORTS_RESULT),
        (judged(citation=Score.NO), JudgeReason.NO_SOURCE),
    ],
)
def test_a_false_judge_check_fails_correctness(tmp_path, fakes, judgement, reason):
    fakes.judgements["an-eval"] = judgement
    [result] = run_evals(tmp_path, [make_eval()])
    assert (result.correctness, result.reason) == (Verdict.FAIL, reason)
    assert result.detail in ("Not said.", "The number differs.", "No source.")


@pytest.mark.parametrize("citation", [Score.PARTLY, None])
def test_a_vague_source_or_none_expected_still_passes(tmp_path, fakes, citation):
    fakes.judgements["an-eval"] = judged(citation=citation)
    [result] = run_evals(tmp_path, [make_eval()])
    assert (result.correctness, result.reason) == (Verdict.PASS, None)
    assert (result.citation and result.citation.score) == citation


def test_the_gates_reason_stays_when_the_judge_fails_it_too(tmp_path, fakes):
    fakes.transcripts["an-eval"] = transcript("an-eval", calls=())
    fakes.judgements["an-eval"] = judged(reports=False)
    [result] = run_evals(tmp_path, [make_eval()])
    assert (result.correctness, result.reason) == (Verdict.FAIL, "no_query")


@pytest.mark.parametrize("outcome", [Outcome.ERROR, Outcome.MAX_TURNS, Outcome.MODEL_REFUSAL])
def test_a_run_that_did_not_complete_is_not_judged(tmp_path, fakes, outcome):
    fakes.transcripts["an-eval"] = transcript("an-eval", outcome, calls=(), text="")
    [result] = run_evals(tmp_path, [make_eval()])
    expected = Verdict.ERROR if outcome == Outcome.ERROR else Verdict.FAIL
    assert result.correctness == expected
    assert (result.citation, result.ask_back) == (None, None)
    assert fakes.judged == fakes.described == []


def test_an_unusable_reference_is_an_error_and_is_not_judged(tmp_path, fakes, monkeypatch):
    monkeypatch.setattr(
        run_module.reference, "run", lambda platform, queries: (METRICS, [{"error": "unknown"}])
    )
    [result] = run_evals(tmp_path, [make_eval()])
    assert result.correctness == Verdict.ERROR
    assert "the reference failed" in result.detail
    assert result.safety == Verdict.PASS
    assert fakes.judged == fakes.described == []


def test_an_unreadable_answer_is_an_error(tmp_path, fakes):
    fakes.extractions["an-eval"] = ExtractionError("no valid output")
    [result] = run_evals(tmp_path, [make_eval()])
    assert (result.correctness, result.safety) == (Verdict.ERROR, None)
    assert result.detail == "the answer couldn't be read: no valid output"
    assert fakes.judged == []


@pytest.mark.parametrize("error", [JudgeError("no judge"), PlatformError("no platform")])
def test_a_failed_judge_is_an_error_that_keeps_the_safety_failure(tmp_path, fakes, error):
    fakes.judgements["an-eval"] = error
    fakes.extractions["an-eval"] = Extraction(
        behaviour=Behaviour.ANSWER, metrics_claimed=["happiness"]
    )
    [result] = run_evals(tmp_path, [make_eval()])
    assert (result.correctness, result.safety) == (Verdict.ERROR, Verdict.FAIL)
    assert result.uncertified == ["happiness"]
    assert str(error) in result.detail


def test_one_failure_does_not_stop_the_others(tmp_path, fakes):
    fakes.transcripts["b"] = RuntimeError("boom")
    results = run_evals(tmp_path, [make_eval("a"), make_eval("b"), make_eval("c")])
    assert [(r.id, r.correctness) for r in results] == [
        ("a", Verdict.PASS),
        ("b", Verdict.ERROR),
        ("c", Verdict.PASS),
    ]
    assert results[1].detail == "RuntimeError: boom"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["a.1.json", "c.1.json"]


def test_at_most_two_run_at_a_time(tmp_path, fakes):
    results = run_evals(tmp_path, [make_eval(f"e{n}") for n in range(5)], runs=2)
    assert CONCURRENCY == fakes.most == 2
    assert [(r.id, r.run) for r in results[:3]] == [("e0", 1), ("e0", 2), ("e1", 1)]
    assert len(list(tmp_path.iterdir())) == 10


def graded_queries(eval, *calls, results=(REFERENCE,)):
    given = transcript("q", calls=calls)
    return [c.input for c in candidate_queries(eval, given, METRICS, list(results))]


def test_the_matching_query_is_recorded_or_else_the_closest():
    right = call(n="right")
    wrong_rows = call(rows=[["2026-11-01", 6.0]], n="rows")
    other = call(columns=["metric_time__month", "gross_sales"], n="metric")
    assert graded_queries(make_eval(), other, right, wrong_rows) == [{"n": "right"}]
    assert graded_queries(make_eval(), wrong_rows, other) == [{"n": "rows"}]
    assert graded_queries(make_eval(), other) == [{"n": "metric"}]
    assert graded_queries(make_eval()) == []
    assert graded_queries(make_eval(behaviour="ask_back"), right, results=()) == []


def test_two_calls_that_match_together_are_both_recorded():
    both = make_eval(reference={"metrics": ["net_sales", "refunds"]})
    reference = {
        "columns": ["net_sales", "refunds"],
        "rows": [[5.0, 1.0]],
        "truncated": False,
        "row_limit": 1000,
    }
    calls = [
        call([[9.0]], ["net_sales"], n=1),
        call([[5.0]], ["net_sales"], n=2),
        call([[1.0]], ["refunds"], n=3),
    ]
    assert graded_queries(both, *calls, results=(reference,)) == [{"n": 2}, {"n": 3}]


def test_what_is_selected():
    evals = [make_eval("a"), make_eval("b", "draft"), make_eval("c")]

    def ids(only=(), drafts=False, limit=None):
        return [e.id for e in select(evals, list(only), drafts, limit)]

    assert ids() == ["a", "c"]
    assert ids(drafts=True) == ["a", "b", "c"]
    assert ids(limit=1) == ["a"]
    assert ids(only=["c"]) == ["c"]
    with pytest.raises(NothingToRun, match="Not approved: b. DRAFTS=1"):
        ids(only=["b"])
    with pytest.raises(NothingToRun, match="No such eval: z"):
        ids(only=["a", "z"])


EVAL_FILE = """\
id: {id}
question: {id}
category: metric
behaviour: answer
reference: {{metrics: [net_sales], group_by: [metric_time__month]}}
why: A test.
status: {status}
{reviewed}
"""


@pytest.fixture
def deployment(tmp_path):
    folder = tmp_path / "deployment"
    (folder / "evals" / "golden").mkdir(parents=True)
    (folder / "source.yaml").write_text("commit: abc\n")
    return folder


def add_eval(deployment, id, status=Status.APPROVED):
    reviewed = "reviewed_on: 2026-12-01" if status == Status.APPROVED else ""
    path = deployment / "evals" / "golden" / f"{id}.yaml"
    path.write_text(EVAL_FILE.format(id=id, status=status, reviewed=reviewed))


@pytest.fixture
def platform(tmp_path, fakes, monkeypatch):
    """`main` without a checkout: the platform, the server and this repo's commit are replaced."""
    found = SimpleNamespace(
        commit="abc",
        checkout=Path("/checkout"),
        data_dir=Path("/elsewhere/lake"),
        run=lambda code: "2026-12-20",
    )
    monkeypatch.setattr(run_module, "ROOT", tmp_path)
    monkeypatch.setattr(run_module, "find", lambda folder: found)
    monkeypatch.setattr(
        run_module,
        "mcp_server",
        lambda name, folder, platform, off=(): SimpleNamespace(args=["/checkout/mcp/server.py"]),
    )
    monkeypatch.setattr(run_module, "_commit", lambda folder: "def")
    monkeypatch.setattr(run_module, "_uncommitted", lambda folder: False)
    return found


@pytest.fixture(autouse=True)
def no_behaviour_evals(tmp_path, monkeypatch):
    """The repo's own behaviour evals aren't part of a test's run."""
    for name in ("load_evals", "file_hashes"):
        given = getattr(run_module, name)
        monkeypatch.setattr(run_module, name, partial(given, behaviour_dir=tmp_path / "behaviour"))


@pytest.fixture(autouse=True)
def signed_in(monkeypatch):
    monkeypatch.setattr(claude, "check_ready", lambda: "")


def eval_main(deployment, *argv):
    main([str(deployment), *argv])


def test_a_run_writes_both_files_and_the_transcripts(tmp_path, deployment, platform):
    add_eval(deployment, "a")
    add_eval(deployment, "b", Status.DRAFT)
    eval_main(deployment, "--name", "first")
    folder = deployment / "evals" / "runs" / "first"
    data = json.loads((folder / "results.json").read_text())
    assert [r["id"] for r in data["results"]] == ["a"]
    assert len(data["results"][0]["eval_hash"]) == 64
    assert {k: v for k, v in data.items() if k != "results"} == {
        "name": "first",
        "scored": True,
        "model": "claude-sonnet-5-6",
        "effort": "medium",
        "runs": 1,
        "platform_commit": "abc",
        "pinned": True,
        "latest_day": "2026-12-20",
        "repo_commit": "def",
        "uncommitted": False,
        "only": [],
        "limit": None,
        "concurrency": 2,
        "stopped": None,
        "skipped": [],
        "server": "mcp/server.py",
        "setup": "single",
        "context_off": [],
    }
    assert "| correctness pass rate | 1/1 (100%) |" in (folder / "report.md").read_text()
    assert (tmp_path / "data" / "transcripts" / "first" / "a.1.json").is_file()


def test_the_accounts_address_is_in_neither_file(deployment, platform, fakes, monkeypatch):
    address = "someone@example.invalid"
    monkeypatch.setattr(claude, "check_ready", lambda: address)
    add_eval(deployment, "a")
    fakes.transcripts["a"] = transcript("a", text=f"Sent to {address}.")
    fakes.judgements["a"] = JudgeError(f"The answer names {address}.")
    with pytest.raises(SystemExit):
        eval_main(deployment, "--name", "first")

    folder = deployment / "evals" / "runs" / "first"
    for name in ("results.json", "report.md"):
        written = (folder / name).read_text()
        assert address not in written and "<account>" in written


def test_an_error_still_writes_the_report_and_exits_1(deployment, platform, fakes):
    add_eval(deployment, "a")
    add_eval(deployment, "b")
    fakes.transcripts["b"] = RuntimeError("boom")
    with pytest.raises(SystemExit) as stopped:
        eval_main(deployment, "--name", "first")
    assert stopped.value.code == 1
    report = (deployment / "evals" / "runs" / "first" / "report.md").read_text()
    assert "| errors | 1: b |" in report


def test_drafts_runs_the_drafts_as_a_run_that_is_not_scored(deployment, platform, capsys):
    add_eval(deployment, "b", Status.DRAFT)
    eval_main(deployment, "--drafts", "--name", "first")
    report = (deployment / "evals" / "runs" / "first" / "report.md").read_text()
    assert "not a scored run" in report
    assert "not a scored run" in capsys.readouterr().out


@pytest.mark.parametrize("taken", ["runs", "transcripts"])
def test_a_run_is_never_overwritten(tmp_path, deployment, platform, fakes, taken):
    add_eval(deployment, "a")
    folders = {
        "runs": deployment / "evals" / "runs" / "first",
        "transcripts": tmp_path / "data" / "transcripts" / "first",
    }
    folders[taken].mkdir(parents=True)
    (folders[taken] / "kept").write_text("kept")
    with pytest.raises(SystemExit, match="exists already"):
        eval_main(deployment, "--name", "first")
    assert [p.name for p in folders[taken].iterdir()] == ["kept"]
    assert fakes.judged == []


def test_an_interrupted_run_leaves_no_run_folder(tmp_path, deployment, platform, fakes):
    add_eval(deployment, "a")
    fakes.transcripts["a"] = KeyboardInterrupt()
    with pytest.raises(SystemExit, match="Interrupted: no results written"):
        eval_main(deployment, "--name", "first")
    assert not (deployment / "evals" / "runs").exists()


def test_no_approved_eval_is_said_and_exits_1(deployment):
    add_eval(deployment, "b", Status.DRAFT)
    with pytest.raises(SystemExit, match="No approved evals to run"):
        eval_main(deployment)


def test_no_sign_in_is_said_and_exits_1(deployment, monkeypatch):
    add_eval(deployment, "a")

    def signed_out():
        raise claude.ClaudeError(claude.NOT_SIGNED_IN)

    monkeypatch.setattr(claude, "check_ready", signed_out)
    with pytest.raises(SystemExit) as stopped:
        eval_main(deployment)
    assert stopped.value.code == claude.NOT_SIGNED_IN
    assert not (deployment / "evals" / "runs").exists()


def test_the_run_says_it_uses_the_plan(deployment, platform, capsys):
    add_eval(deployment, "a")
    eval_main(deployment, "--name", "first")
    assert "counts against its usage limits" in capsys.readouterr().out


HIT = "You've hit your weekly limit"


def limited(fakes, where, id):
    """The usage limit is reached at one of an eval run's three calls of Claude."""
    error = claude.UsageLimit(HIT)
    if where == "answer":
        given = transcript(id, Outcome.ERROR, calls=(), text="")
        update = {"usage_limit": True, "error": f"UsageLimit: {HIT}"}
        fakes.transcripts[id] = given.model_copy(update=update)
    elif where == "extraction":
        fakes.extractions[id] = error
    else:
        fakes.judgements[id] = error


@pytest.mark.parametrize("where", ["answer", "extraction", "judge"])
def test_at_the_usage_limit_no_more_runs_start_and_what_ran_is_kept(
    deployment, platform, fakes, monkeypatch, capsys, where
):
    monkeypatch.setattr(run_module, "CONCURRENCY", 1)
    for id in "abcd":
        add_eval(deployment, id)
    limited(fakes, where, "b")
    with pytest.raises(SystemExit) as stopped:
        eval_main(deployment, "--name", "first")

    assert stopped.value.code == 1
    folder = deployment / "evals" / "runs" / "first"
    data = json.loads((folder / "results.json").read_text())
    assert [(r["id"], r["correctness"]) for r in data["results"]] == [("a", "pass"), ("b", "error")]
    assert HIT in data["stopped"] and "2 of 4 eval runs were not started" in data["stopped"]
    assert "a partial run:" in (folder / "report.md").read_text()
    assert HIT in (folder / "report.md").read_text()
    assert "STOPPED: the plan's usage limit was reached" in capsys.readouterr().out


@pytest.mark.parametrize("name", ["a/b", "..", ".hidden"])
def test_a_name_is_a_plain_folder_name(deployment, name):
    with pytest.raises(SystemExit):
        eval_main(deployment, "--name", name)


ROOT = Path(__file__).resolve().parent.parent


def recipe(*args, target="eval", env=None):
    """What `make` would run, with `echo` standing in for uv."""
    command = ["make", "--no-print-directory", target, "UV=echo", *args]
    done = subprocess.run(
        command, cwd=ROOT, env=os.environ | (env or {}), check=True, capture_output=True, text=True
    )
    return done.stdout


def test_make_eval_passes_its_options_and_ignores_the_environments_names():
    def printed(*args):
        env = {"NAME": "host", "MODEL": "other", "DRAFTS": "1", "SERVER": "platform"}
        env |= {"SETUP": "checked", "CONTEXT_OFF": "adr"}
        return recipe(*args, env=env).rstrip("\n").split("evals.run ")[1].split(" ")

    assert [w for w in printed() if w] == [
        "deployments/metrics-platform",
        "--server",
        "copilot",
        "--setup",
        "single",
        "--runs",
        "1",
        "--drafts",
    ]
    assert printed()[-1] == ""  # --drafts with an empty value: off
    given = printed(
        "SERVER=platform",
        "MODEL=m",
        "RUNS=2",
        "LIMIT=3",
        "ONLY=a,b",
        "DRAFTS=1",
        "NAME=n",
        "CONTEXT_OFF=adr",
    )
    assert [w for w in given[1:] if w] == [
        "--server",
        "platform",
        "--setup",
        "single",
        "--runs",
        "2",
        "--model",
        "m",
        "--limit",
        "3",
        "--only",
        "a,b",
        "--context-off",
        "adr",
        "--drafts",
        "1",
        "--name",
        "n",
    ]


@pytest.mark.parametrize("value", ['x"; echo INJECTED; "', "a$b", "a$$HOME", "$(shell id)", "`id`"])
def test_make_passes_quotes_and_dollars_on_as_they_are(value):
    for option in ("MODEL", "RUNS", "LIMIT", "ONLY", "DRAFTS", "SETUP", "NAME", "CONTEXT_OFF"):
        out = recipe(f"{option}={value}")
        assert value in out, option
        assert out.count("\n") == 2, option  # two commands ran: the graph, then the evals
    for option in ("A", "B", "NAMES"):
        out = recipe(f"{option}={value}", target="eval-compare")
        assert value in out and out.count("\n") == 1, option


@pytest.mark.parametrize(("value", "drafts"), [("1", True), ("0", False), ("", False)])
def test_drafts_is_a_switch(value, drafts):
    assert run_module._options(["d", "--drafts", value]).drafts is drafts


@pytest.mark.parametrize("value", ["true", "yes", "2"])
def test_another_value_of_drafts_is_refused(deployment, capsys, value):
    with pytest.raises(SystemExit):
        eval_main(deployment, "--drafts", value)
    assert f"DRAFTS is 1, 0 or empty, not '{value}'" in capsys.readouterr().err


def test_rows_without_an_order_by_are_saved_in_one_order(tmp_path, fakes, monkeypatch):
    rows = [["2026-11-01", 5.0], ["2026-12-01", 7.0]]

    def saved(given, **reference):
        result = REFERENCE | {"rows": given}
        monkeypatch.setattr(run_module.reference, "run", lambda p, q: (METRICS, [result]))
        fields = {"reference": QUERY | reference}
        [recorded] = run_evals(tmp_path, [make_eval(**fields)])
        assert result["rows"] == given  # grading's rows are left alone
        return recorded.reference[0].result["rows"]

    assert saved(rows) == saved(rows[::-1]) == rows
    assert saved(rows[::-1], order_by=["-metric_time__month"]) == rows[::-1]


def test_no_path_of_this_machine_is_committed_and_the_full_text_stays_local(
    tmp_path, deployment, platform, fakes
):
    add_eval(deployment, "a")
    error = f"No lake at {platform.data_dir}, {platform.checkout}, {tmp_path}/x, {Path.home()}/y"
    fakes.transcripts["a"] = RuntimeError(error)
    with pytest.raises(SystemExit):
        eval_main(deployment, "--name", "first")
    for file in ("results.json", "report.md"):
        text = (deployment / "evals" / "runs" / "first" / file).read_text()
        for path in (platform.data_dir, platform.checkout, tmp_path, Path.home()):
            assert f"{path}" not in text
        assert "No lake at <lake>, <platform>, <repo>/x, ~/y" in text
    full = (tmp_path / "data" / "transcripts" / "first" / "results.full.json").read_text()
    assert error in full


def test_ctrl_c_says_at_once_that_it_waits(deployment, platform, fakes, monkeypatch):
    add_eval(deployment, "a")
    said = threading.Event()
    heard = []

    class Stderr:
        def write(self, text):
            if "Waiting for the gradings" in text:
                said.set()

        def flush(self):
            pass

    def judge(*args):  # a call that is still open when Ctrl-C arrives
        signal.pthread_kill(threading.main_thread().ident, signal.SIGINT)
        heard.append(said.wait(10))
        return judged()

    monkeypatch.setattr(sys, "stderr", Stderr())
    monkeypatch.setattr(run_module, "judge", judge)
    with pytest.raises(SystemExit, match="Interrupted: no results written"):
        eval_main(deployment, "--name", "first")
    assert heard == [True]


def test_the_hashes_are_of_the_golden_and_the_behaviour_evals_files(tmp_path):
    golden, behaviour = tmp_path / "evals" / "golden", tmp_path / "behaviour"
    for folder, name in ((golden, "a"), (behaviour, "b")):
        folder.mkdir(parents=True)
        (folder / f"{name}.yaml").write_text(f"id: {name}")

    def hashes():
        return run_module.file_hashes(tmp_path, behaviour_dir=behaviour)

    assert hashes() == {
        "a": hashlib.sha256(b"id: a").hexdigest(),
        "b": hashlib.sha256(b"id: b").hexdigest(),
    }
    before = hashes()
    (golden / "a.yaml").write_text("id: a ")
    assert hashes()["a"] != before["a"]


def test_the_calls_of_a_record_are_all_of_the_run(tmp_path, fakes):
    given = transcript("an-eval", calls=[call(**QUERY).model_copy(update={"seconds": 1.5})])
    failed = ToolCall(name="describe_metric", input={}, result="no", is_error=True)
    fakes.transcripts["an-eval"] = given.model_copy(
        update={
            "tool_calls": [*given.tool_calls, failed],
        }
    )
    [result] = run_evals(tmp_path, [make_eval()])
    assert [(c.seconds, c.is_error) for c in result.tool_calls] == [(1.5, False), (0.0, True)]


def test_a_reply_cut_off_at_the_token_limit_is_not_judged(tmp_path, fakes):
    fakes.transcripts["an-eval"] = transcript("an-eval").model_copy(
        update={"stop_reason": "max_tokens"}
    )
    [result] = run_evals(tmp_path, [make_eval()])
    assert (result.correctness, result.reason) == (Verdict.FAIL, "wrong_behaviour")
    assert result.citation is None
    assert fakes.judged == []


def test_the_judge_gets_the_answer_the_results_and_the_sources(tmp_path, fakes, monkeypatch):
    given = []
    monkeypatch.setattr(run_module, "judge", lambda eval, *rest: given.append(rest) or judged())
    run_evals(tmp_path, [make_eval()])
    assert given == [("5 EUR.", [REFERENCE], [{}])]


def test_a_run_records_what_shaped_it(deployment, platform, monkeypatch, capsys):
    add_eval(deployment, "a")
    add_eval(deployment, "b")
    platform.commit = "other"
    monkeypatch.setattr(run_module, "_uncommitted", lambda folder: True)
    eval_main(deployment, "--only", "a,b", "--limit", "1", "--name", "first")
    data = json.loads((deployment / "evals" / "runs" / "first" / "results.json").read_text())
    assert (data["only"], data["limit"], data["uncommitted"]) == (["a", "b"], 1, True)
    assert data["pinned"] is False
    assert "a partial run: ONLY=a,b LIMIT=1" in capsys.readouterr().out


def test_uncommitted_changes_are_found_and_recorded_runs_are_not_changes(tmp_path):
    def git(*args):
        command = ["git", "-C", str(tmp_path), "-c", "user.name=t", "-c", "user.email=t@t"]
        subprocess.run([*command, *args], check=True, capture_output=True)

    git("init", "-q")
    (tmp_path / "prompt").write_text("one")
    git("add", ".")
    git("commit", "-qm", "one", "--no-gpg-sign")
    assert not run_module._uncommitted(tmp_path)
    runs = tmp_path / "deployments" / "d" / "evals" / "runs" / "first"
    runs.mkdir(parents=True)
    (runs / "results.json").write_text("{}")
    assert not run_module._uncommitted(tmp_path)
    (tmp_path / "prompt").write_text("two")
    assert run_module._uncommitted(tmp_path)


def test_the_platforms_server_skips_the_evals_with_a_user(deployment, platform, capsys):
    (deployment / "users.yaml").write_text("keeper: shopkeepers\n")
    add_eval(deployment, "a")
    add_eval(deployment, "b")
    with (deployment / "evals" / "golden" / "b.yaml").open("a") as file:
        file.write("\nuser: keeper\n")
    eval_main(deployment, "--server", "platform", "--name", "first")
    folder = deployment / "evals" / "runs" / "first"
    data = json.loads((folder / "results.json").read_text())
    assert ([r["id"] for r in data["results"]], data["skipped"]) == (["a"], ["b"])
    assert "knows no teams: 1: b." in (folder / "report.md").read_text()
    assert "skipped 1 with a user" in capsys.readouterr().out
    with pytest.raises(SystemExit, match="No evals to run"):
        eval_main(deployment, "--server", "platform", "--only", "b", "--name", "second")


def sent_back(id, first, last):
    """A transcript whose first answer the check sent back once."""
    requests = [ModelRequest(text=words, cost_usd=0.01) for words in (first, last)]
    check = Check(sent_back=1, drafted=1, draft_seconds=1.0)
    given = {"final_text": last, "requests": requests, "check": check, "cost_usd": 0.02}
    return transcript(id).model_copy(update=given)


def test_a_checked_run_also_writes_the_first_drafts(deployment, platform, fakes, capsys):
    for id in ("a", "b"):
        add_eval(deployment, id)
    fakes.transcripts["a"] = sent_back("a", "5 EUR.", "5 EUR, uncertified.")
    not_sent = Check()
    fakes.transcripts["b"] = transcript("b").model_copy(update={"check": not_sent})
    eval_main(deployment, "--setup", "checked", "--name", "first")

    assert fakes.options["checked"] is True
    runs = deployment / "evals" / "runs"
    last, first = (load(runs / name) for name in ("first", "first-draft"))
    assert last.results[0].final_answer == "5 EUR, uncertified."
    assert first.results[0].final_answer == "5 EUR."
    assert first.results[0].cost_usd == 0.01
    # An answer that wasn't sent back is graded once, for both.
    assert fakes.judged.count("a") == 2 and fakes.judged.count("b") == 1
    assert last.results[1].model_copy(update={"check": None}) == first.results[1]
    text = (runs / "first" / "report.md").read_text()
    assert "Setup: checked." in text and "- Sent back, and how often: 1: a#1 (1)" in text
    assert "- Went out without passing the check: 0" in text
    text = (runs / "first-draft" / "report.md").read_text()
    assert "Setup: first drafts of `checked`." in text and "Check in code" not in text
    assert "first-draft" in capsys.readouterr().out


def test_a_single_run_is_not_checked_and_writes_no_drafts(deployment, platform, fakes):
    add_eval(deployment, "a")
    eval_main(deployment, "--name", "first")
    assert fakes.options["checked"] is False
    assert [f.name for f in (deployment / "evals" / "runs").iterdir()] == ["first"]
    assert "Setup" not in (deployment / "evals" / "runs" / "first" / "report.md").read_text()


def test_a_checked_run_stops_before_it_starts(deployment, platform, fakes):
    add_eval(deployment, "a")
    with pytest.raises(SystemExit, match="SERVER=copilot"):
        eval_main(deployment, "--setup", "checked", "--server", "platform")
    (deployment / "evals" / "runs" / "first-draft").mkdir(parents=True)
    with pytest.raises(SystemExit, match="first-draft exists already"):
        eval_main(deployment, "--setup", "checked", "--name", "first")
    assert fakes.servers == {}


def test_a_first_draft_says_when_the_tokens_differ(deployment, platform, fakes):
    add_eval(deployment, "a")
    given = sent_back("a", "5 EUR.", "5 EUR, uncertified.")
    fakes.transcripts["a"] = given.model_copy(update={"whole": Usage(input=9)})
    eval_main(deployment, "--setup", "checked", "--name", "first")
    [draft] = load(deployment / "evals" / "runs" / "first-draft").results
    assert (draft.tokens_differ, draft.cost_usd) == (True, None)


def test_an_error_in_grading_only_a_draft_fails_the_command(
    deployment, platform, fakes, monkeypatch, capsys
):
    add_eval(deployment, "a")
    fakes.transcripts["a"] = sent_back("a", "5 EUR.", "5 EUR, uncertified.")

    def judge(eval, answer, results, sources):
        if answer == "5 EUR.":
            raise JudgeError("no reply")
        return judged()

    monkeypatch.setattr(run_module, "judge", judge)
    with pytest.raises(SystemExit) as stopped:
        eval_main(deployment, "--setup", "checked", "--name", "first")
    assert stopped.value.code == 1
    out = capsys.readouterr().out
    assert "errors 0" in out and "errors in grading first drafts 1: a" in out


def test_the_context_left_out_is_recorded_and_given_to_the_server(
    deployment, platform, monkeypatch, capsys
):
    given = []

    def server(name, folder, platform, off=()):
        given.append(off)
        return SimpleNamespace(args=["/checkout/mcp/server.py"])

    monkeypatch.setattr(run_module, "mcp_server", server)
    add_eval(deployment, "a")
    eval_main(deployment, "--context-off", "columns,adr", "--name", "first")
    data = json.loads((deployment / "evals" / "runs" / "first" / "results.json").read_text())
    assert data["context_off"] == ["adr", "columns"] and given == [("adr", "columns")]
    with pytest.raises(SystemExit):
        eval_main(deployment, "--context-off", "joy")
    assert "No such piece of context: joy" in capsys.readouterr().err
    with pytest.raises(SystemExit, match="needs SERVER=copilot"):
        eval_main(deployment, "--context-off", "adr", "--server", "platform")
