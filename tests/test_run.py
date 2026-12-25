"""The eval run with the agent, the platform and the grading calls replaced."""

import asyncio
import datetime as dt
import json
import os
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest
from evals.agent import NO_CREDENTIALS
from evals.extract import Extraction, ExtractionError
from evals.grade import Verdict
from evals.judge import Checked, JudgeError, Judgement, Score, Scored
from evals.platform import PlatformError
from evals.run import (
    CONCURRENCY,
    Harness,
    JudgeReason,
    NothingToRun,
    candidate_queries,
    cost,
    main,
    run_all,
    select,
)
from evals.spec import Behaviour, Eval, Status
from evals.transcript import ModelRequest, Outcome, ToolCall, Transcript, Usage

from evals import run as run_module

COLUMNS = ["metric_time__month", "net_sales"]
ROWS = [["2026-11-01", 5.0]]
REFERENCE = {"columns": COLUMNS, "rows": ROWS, "truncated": False, "row_limit": 1000, "sql": "s"}
METRICS = [{"name": "net_sales", "label": "Net sales", "synonyms": [], "certified": True}]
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
    )


def judged(must_say=None, reports=True):
    return Judgement(
        citation=Scored(score=Score.YES, reason="c"),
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
        self.running += 1
        self.most = max(self.most, self.running)
        await asyncio.sleep(0.01)
        self.running -= 1
        return self._give(self.transcripts, question, transcript(question))

    def reference(self, platform, queries):
        return METRICS, [dict(REFERENCE) for _ in queries]

    def extract(self, client, question, answer):
        default = Extraction(behaviour=Behaviour.ANSWER, metrics_claimed=["net sales"])
        return self._give(self.extractions, question, default)

    def describe(self, platform, eval):
        self.described.append(eval.id)
        return [{}]

    def judge(self, client, eval, answer, results, sources):
        self.judged.append(eval.id)
        return self._give(self.judgements, eval.id, judged())


@pytest.fixture
def fakes(monkeypatch):
    return Fakes(monkeypatch)


def run_evals(tmp_path, evals, runs=1):
    harness = Harness(None, None, "claude-sonnet-5-6", None, None, tmp_path)
    hashes = {e.id: f"hash of {e.id}" for e in evals}
    return asyncio.run(run_all(harness, evals, runs, hashes))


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
    # 1000 * $2 and 100 * $10, per million
    assert result.cost_usd == pytest.approx(0.003)
    saved = Transcript.model_validate_json((tmp_path / "an-eval.1.json").read_text())
    assert saved == transcript("an-eval")


@pytest.mark.parametrize(
    ("judgement", "reason"),
    [
        (judged(must_say=[Checked(ok=False, reason="Not said.")]), JudgeReason.MUST_SAY),
        (judged(reports=False), JudgeReason.REPORTS_RESULT),
    ],
)
def test_a_false_judge_check_fails_correctness(tmp_path, fakes, judgement, reason):
    fakes.judgements["an-eval"] = judgement
    [result] = run_evals(tmp_path, [make_eval()])
    assert (result.correctness, result.reason) == (Verdict.FAIL, reason)
    assert result.detail in ("Not said.", "The number differs.")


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


def test_at_most_four_run_at_a_time(tmp_path, fakes):
    results = run_evals(tmp_path, [make_eval(f"e{n}") for n in range(5)], runs=2)
    assert CONCURRENCY == fakes.most == 4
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


@pytest.mark.parametrize(
    ("model", "usage", "usd"),
    [
        # $2, $10, $2.50 and $0.10 per million
        ("claude-sonnet-5-6", Usage(input=1_000_000, output=1_000_000), 12.0),
        ("claude-sonnet-5-6", Usage(cache_write=1_000_000, cache_read=1_000_000), 2.60),
        # 100,000 prompt tokens is still the short price: 100,000 * $0.10
        ("claude-haiku-5-5", Usage(input=100_000), 0.01),
        # one more, cache reads among them: 50,000 * $0.50 + 50,001 * $0.05
        ("claude-haiku-5-5", Usage(input=50_000, cache_read=50_001), 0.02750005),
    ],
)
def test_cost(model, usage, usd):
    assert cost(model, [ModelRequest(usage=usage)]) == pytest.approx(usd)


def test_each_request_is_priced_on_its_own_and_an_unknown_model_has_no_price():
    requests = [ModelRequest(usage=Usage(input=60_000))] * 2
    assert cost("claude-haiku-5-5", requests) == pytest.approx(0.012)  # 2 * 60,000 * $0.10
    assert cost("some-model", requests) is None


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


KEYED = SimpleNamespace(api_key="test", auth_token=None, credentials=None)


@pytest.fixture
def platform(tmp_path, fakes, monkeypatch):
    """`main` without a checkout: the platform, the server and this repo's commit are replaced."""
    found = SimpleNamespace(
        commit="abc",
        checkout=Path("/checkout"),
        run=lambda code: "2026-12-20",
    )
    monkeypatch.setattr(run_module, "ROOT", tmp_path)
    monkeypatch.setattr(run_module, "find", lambda folder: found)
    monkeypatch.setattr(
        run_module,
        "platform_server",
        lambda platform: SimpleNamespace(args=["/checkout/mcp/server.py"]),
    )
    monkeypatch.setattr(run_module, "_commit", lambda folder: "def")
    return found


def eval_main(deployment, *argv):
    main([str(deployment), *argv], agent=KEYED, grader=KEYED)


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
        "server": "mcp/server.py",
    }
    assert "| correctness pass rate | 1/1 (100%) |" in (folder / "report.md").read_text()
    assert (tmp_path / "data" / "transcripts" / "first" / "a.1.json").is_file()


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


def test_missing_credentials_are_said_and_exit_1(deployment):
    add_eval(deployment, "a")
    none = SimpleNamespace(api_key=None, auth_token=None, credentials=None)
    with pytest.raises(SystemExit) as stopped:
        main([str(deployment)], agent=none)
    assert stopped.value.code == NO_CREDENTIALS
    assert not (deployment / "evals" / "runs").exists()


@pytest.mark.parametrize("name", ["a/b", "..", ".hidden"])
def test_a_name_is_a_plain_folder_name(deployment, name):
    with pytest.raises(SystemExit):
        eval_main(deployment, "--name", name)


def test_make_eval_passes_its_options_and_ignores_the_environments_names():
    root = Path(__file__).resolve().parent.parent
    # `echo` stands in for uv, so the recipe prints what it would run.
    command = ["make", "--no-print-directory", "eval", "UV=echo"]

    def printed(*args):
        env = os.environ | {"NAME": "host", "MODEL": "other", "DRAFTS": "1"}
        done = subprocess.run(
            [*command, *args], cwd=root, env=env, check=True, capture_output=True, text=True
        )
        return done.stdout.split("evals.run ")[1].split()

    assert printed() == ["deployments/metrics-platform", "--runs", "1"]
    assert printed("MODEL=m", "RUNS=2", "LIMIT=3", "ONLY=a,b", "DRAFTS=1", "NAME=n")[1:] == [
        "--runs",
        "2",
        "--model",
        "m",
        "--limit",
        "3",
        "--only",
        "a,b",
        "--drafts",
        "--name",
        "n",
    ]
