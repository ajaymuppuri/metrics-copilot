"""The web page's server and what it shows (ADR-0045), with a stand-in for `claude`."""

import http.client
import json
import os
import signal
import subprocess
import sys
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace

import pytest
from agents import check
from copilot import verdicts
from evals.agent import CUT_OFF
from evals.claude import Server
from evals.transcript import Check, Outcome, ToolCall, Transcript
from web import view
from web.server import HEADERS, MAX_BODY, Asker, Page, collect_ended

LINE = check.LINE.format("core_metrics.revenue_events")
SOURCE = {"certified": True, "metrics": ["net_revenue"], "tables": ["core_metrics.daily_revenue"]}
BY_SQL = {"certified": False, "label": "uncertified", "tables": ["core_metrics.revenue_events"]}
UP_TO = {"core_metrics.daily_revenue": "2026-12-31"}
ROWS = {"columns": ["net_revenue"], "rows": [[5]], "truncated": False, "sql": "SELECT 5"}
METRIC = {"source": SOURCE, "data_up_to": UP_TO, "warnings": []} | ROWS
SQL = {"source": BY_SQL, "data_up_to": {}, "warnings": []} | ROWS

# A `claude` that asks for one result, logs it as the copilot's server does, and has it checked.
SCRIPT = """
import json, os, pathlib, sys, time
sys.path.insert(0, {tests!r})
from fake_claude import *

def events(args, prompt):
    [server] = json.loads(option(args, "--mcp-config"))["mcpServers"].values()
    hook = json.loads(option(args, "--settings"))["hooks"]["Stop"][0]["hooks"][0]
    notes = pathlib.Path(hook["args"][-1])
    notes.mkdir(parents=True, exist_ok=True)
    log = pathlib.Path(server["env"]["COPILOT_QUERY_LOG"])
    line = {{"tool": "run_metric_query", "arguments": {{"metrics": ["net_revenue"]}}}}
    log.write_text(json.dumps(line | {{"sql": "SELECT 5"}}) + chr(10))
    pathlib.Path(os.environ["FAKE_CLAUDE"], "pid").write_text(str(os.getpid()))
    yield init(args)
    yield from request(use("run_metric_query", {{"metrics": ["net_revenue"]}}), stop="tool_use")
    yield tool_result("toolu_1", {result!r})
    time.sleep({sleep})
    lines = [{{"source": {{}}}}, *{verdicts!r}]
    (notes / "s.p.jsonl").write_text("".join(json.dumps(x) + chr(10) for x in lines))
    yield from {answers}
    yield result(modelUsage=model_usage(input=1000, output=20))
"""


@pytest.fixture
def scripted(fake_claude, request):
    def script(answers='request(text("Net revenue is 5."))', given=METRIC, sleep=0, passed=True):
        verdict = {"verdict": "ok" if passed else "gave up", "reason": "" if passed else "no label"}
        text = SCRIPT.format(
            tests=str(request.path.parent),
            result=json.dumps(given),
            sleep=sleep,
            verdicts=[verdict],
            answers=answers,
        )
        fake_claude.behaviour(text)

    script()
    return script


@pytest.fixture
def page(tmp_path, monkeypatch):
    monkeypatch.setenv("COPILOT_QUERY_LOG", str(tmp_path / "queries.jsonl"))
    server = Server(command="python", args=["server.py"], env={"COPILOT_USER": "keeper"})
    page = Page(Asker(server, tmp_path / "logs", tmp_path / "usage.jsonl"))
    threading.Thread(target=page.serve_forever, args=(0.05,), daemon=True).start()
    yield page
    page.shutdown()
    page.close()


@contextmanager
def sent(page, path="/ask", method="POST", body=b'{"question": "How much?"}', **headers):
    """A request as the page makes it, with other headers where a test gives them."""
    given = {
        "Host": page.host,
        "Origin": f"http://{page.host}",
        "X-Secret": page.secret,
        "Content-Type": "application/json",
    }
    given |= {name.replace("_", "-"): value for name, value in headers.items()}
    connection = http.client.HTTPConnection("127.0.0.1", page.server_port, timeout=20)
    given = {name: value for name, value in given.items() if value is not None}
    connection.request(method, path, body, given)
    reply = connection.getresponse()
    try:
        yield reply
    finally:
        reply.close()
        connection.close()


def ask(page):
    with sent(page) as reply:
        assert reply.status == 200
        return [json.loads(line) for line in reply if b'"alive"' not in line]


def lines(file):
    return [json.loads(line) for line in file.read_text().splitlines()]


def gone(folder):
    """Whether the stand-in that wrote its process id has ended."""
    try:
        os.kill(int((folder / "pid").read_text()), 0)
    except ProcessLookupError:
        return True
    return False


def wait_for(check, seconds=10):
    until = time.monotonic() + seconds
    while not check():
        assert time.monotonic() < until
        time.sleep(0.02)


def test_an_answer_comes_with_its_steps_source_and_what_it_used(page, scripted, tmp_path):
    first, answer = ask(page)
    assert first == {"type": "step", "words": "Queries net revenue"}
    assert answer["text"] == [["p", ["Net revenue is 5."]]]
    assert (answer["problem"], answer["label"]) == ("", "certified")
    table = "core_metrics.daily_revenue (data up to 2026-12-31)"
    assert answer["sources"] == ["net_revenue", table]
    assert (answer["tokens"], answer["cost_usd"]) == (1020, 0.003)
    [step] = answer["steps"]
    assert (step["tables"][0]["rows"], step["sql"]) == ([[5]], "SELECT 5")

    [used] = lines(tmp_path / "usage.jsonl")
    assert (used["setup"], used["tool_calls"], used["plan"]) == ("checked", 1, None)
    assert used["tokens"] == {"input": 1000, "output": 20, "cache_read": 0, "cache_write": 0}
    assert "How much?" not in (tmp_path / "usage.jsonl").read_text()
    # The question's own log went into the user's.
    assert [x["sql"] for x in lines(tmp_path / "queries.jsonl")] == ["SELECT 5"]
    assert list((tmp_path / "logs").iterdir()) == []


def test_the_copilots_server_starts_as_the_user(page, scripted, fake_claude):
    ask(page)
    [call] = fake_claude.calls
    config = json.loads(call["args"][call["args"].index("--mcp-config") + 1])
    assert config["mcpServers"]["data"]["env"]["COPILOT_USER"] == "keeper"


def test_an_answer_that_was_sent_back_is_not_shown(page, scripted):
    answers = 'request(text("DRAFT")) + [feedback("no label")] + request(text("Net revenue: 5."))'
    scripted(answers)
    *steps, answer = ask(page)
    assert "sent the answer back" in steps[-1]["words"]
    assert answer["text"] == [["p", ["Net revenue: 5."]]]
    assert "DRAFT" not in json.dumps([steps, answer])


def test_an_answer_that_never_passed_says_so(page, scripted):
    scripted(passed=False)
    assert "did not pass the check" in ask(page)[-1]["problem"]


@pytest.mark.parametrize(
    "headers",
    [
        {"Host": "evil.example"},
        {"Host": "localhost:80"},
        {"Origin": "http://evil.example"},
        {"Origin": None},
        {"X_Secret": "wrong"},
        {"X_Secret": None},
    ],
)
@pytest.mark.parametrize("path", ["/ask", "/stop"])
def test_only_the_own_page_can_ask(page, scripted, fake_claude, headers, path):
    with sent(page, path, **headers) as reply:
        assert reply.status == 403
    assert fake_claude.calls == [] and not page.asker.stopped


def test_another_host_name_gets_no_page(page):
    with sent(page, "/", "GET", None, Host="evil.example") as reply:
        assert reply.status == 403


def test_it_listens_on_this_computer_only(page):
    assert page.server_address[0] == "127.0.0.1"
    assert page.address == f"http://127.0.0.1:{page.server_port}/#{page.secret}"
    assert Page(page.asker).secret != page.secret


def test_a_get_only_gives_the_pages_files(page, scripted, fake_claude):
    for path, kind in (("/", "text/html"), ("/page.js", "javascript"), ("/page.css", "css")):
        with sent(page, path, "GET", None) as reply:
            body = reply.read().decode()
            assert reply.status == 200 and kind in reply.headers["Content-Type"]
            assert {name: reply.headers[name] for name in HEADERS} == HEADERS
            assert page.secret not in body
            # Nothing is loaded from elsewhere, and nothing is put in as HTML.
            assert "//" not in body.replace("// ", "") and "innerHTML" not in body
    for path in ("/ask", "/stop", "/../server.py", "/server.py"):
        with sent(page, path, "GET", None) as reply:
            assert reply.status == 404
    assert fake_claude.calls == []


@pytest.mark.parametrize(
    ("options", "status"),
    [
        ({"Content_Type": "text/plain"}, 415),
        ({"body": b"x" * (MAX_BODY + 1)}, 413),
        ({"body": b"{"}, 400),
        ({"body": b"[]"}, 400),
        ({"body": b'{"question": 5}'}, 400),
        ({"body": b'{"question": "  "}'}, 400),
        ({"path": "/other"}, 404),
    ],
)
def test_a_wrong_request_asks_nothing(page, scripted, fake_claude, options, status):
    with sent(page, **options) as reply:
        assert reply.status == status
    assert fake_claude.calls == [] and not page.asker.busy.locked()


def test_a_second_question_is_refused_while_one_runs(page, scripted, fake_claude):
    scripted(sleep=30)
    with sent(page) as first:
        assert b"Queries net revenue" in first.readline()
        with sent(page) as second:
            assert second.status == 409
        with sent(page, "/stop", body=b"{}") as stopped:
            assert stopped.status == 200
        last = json.loads(first.read().splitlines()[-1])
        assert last["type"] == "stopped" and 0 < last["seconds"] < 20
    assert len(fake_claude.calls) == 1
    scripted()
    assert ask(page)[-1]["type"] == "answer"  # and the next one works


def test_stopping_ends_claude_and_keeps_the_query_log(page, scripted, fake_claude, tmp_path):
    scripted(sleep=30)
    with sent(page) as reply:
        reply.readline()
        page.asker.stop()
        reply.read()
    wait_for(lambda: not page.asker.busy.locked())
    assert gone(fake_claude.folder)
    assert len(lines(tmp_path / "queries.jsonl")) == 1
    assert not (tmp_path / "usage.jsonl").exists()


def test_a_stop_before_claude_starts_counts(page, scripted, fake_claude, monkeypatch):
    monkeypatch.setattr("web.server.claude.check_ready", page.asker.stop)
    [only] = ask(page)
    assert only["type"] == "stopped"


def test_closing_the_page_ends_claude(page, scripted, fake_claude):
    scripted(sleep=30)
    with sent(page) as reply:
        reply.readline()
    wait_for(lambda: not page.asker.busy.locked())
    assert gone(fake_claude.folder)


def test_ending_the_server_ends_claude(page, scripted, fake_claude):
    scripted(sleep=30)
    with sent(page) as reply:
        reply.readline()
        page.close()
        assert gone(fake_claude.folder)


def start(deployment, tmp_path, user="", **env):
    """`make web` as a process of its own, with nothing asked of a platform unless a test wants it."""
    packages = Path(__file__).parents[1] / "packages"
    code = (
        "import sys; from pathlib import Path; from web import server;"
        f"server.LOGS = Path({str(tmp_path / 'web')!r});"
    )
    if "METRICS_PLATFORM_DIR" not in env:
        code += (
            "server.find = lambda _: None; server.copilot.command = "
            "lambda *_, user: {'command': 'python', 'args': ['server.py'], 'env': {}};"
        )
    code += "server.main(Path(sys.argv[1]), sys.argv[2])"
    return subprocess.Popen(
        [sys.executable, "-c", code, str(deployment), user],
        env=os.environ | {"PYTHONPATH": str(packages)} | env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )


@pytest.mark.parametrize("number", [signal.SIGINT, signal.SIGTERM, signal.SIGHUP])
def test_ctrl_c_and_a_closed_terminal_end_the_server_and_claude(
    scripted, fake_claude, tmp_path, monkeypatch, number
):
    monkeypatch.setenv("COPILOT_QUERY_LOG", str(tmp_path / "queries.jsonl"))
    scripted(sleep=30)
    process = start(tmp_path, tmp_path, "typo")
    try:
        assert "'typo' is not in" in process.stdout.readline()
        assert "No API key" in process.stdout.readline()
        host, secret = process.stdout.readline().split("http://")[1].strip().split("/#")
        page = SimpleNamespace(host=host, secret=secret, server_port=int(host.split(":")[1]))
        with sent(page) as reply:
            reply.readline()
            process.send_signal(number)
            assert process.wait(15) == 0
        assert gone(fake_claude.folder)
        assert len(lines(tmp_path / "queries.jsonl")) == 1
    finally:
        process.kill()
        process.communicate()


def test_no_lake_stops_the_start_and_says_what_to_do(fake_claude, tmp_path):
    source = "repo: https://example.com/metrics\ncommit: abc\npath: x\nlake: data\ntables: []\n"
    (tmp_path / "source.yaml").write_text(source)
    process = start(tmp_path, tmp_path, METRICS_PLATFORM_DIR=str(tmp_path / "none"))
    out, error = process.communicate(timeout=20)
    assert process.returncode == 1 and "http://" not in out
    assert "make" in error and "Traceback" not in error


def test_the_logs_of_an_ended_server_are_collected_and_a_running_ones_are_left(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("COPILOT_QUERY_LOG", str(tmp_path / "queries.jsonl"))
    ended = subprocess.Popen([sys.executable, "-c", ""])
    ended.wait()
    for name in (str(ended.pid), str(os.getpid())):
        (tmp_path / "web" / name).mkdir(parents=True)
        (tmp_path / "web" / name / "q.jsonl").write_text(json.dumps({"of": name}) + "\n")
    (tmp_path / "web" / str(ended.pid) / ".DS_Store").touch()  # as Finder does
    collect_ended(tmp_path / "web")
    collect_ended(tmp_path / "web")
    assert lines(tmp_path / "queries.jsonl") == [{"of": str(ended.pid)}]
    assert (tmp_path / "web" / str(os.getpid()) / "q.jsonl").exists()
    (tmp_path / "web" / str(ended.pid) / ".DS_Store").unlink()
    collect_ended(tmp_path / "web")
    assert [folder.name for folder in (tmp_path / "web").iterdir()] == [str(os.getpid())]


def test_a_missing_sign_in_says_what_to_do(page, fake_claude):
    fake_claude.status(loggedIn=False)
    with sent(page) as reply:
        assert reply.status == 503 and "/login" in json.loads(reply.read())["message"]
    assert not page.asker.busy.locked()


def transcript(*calls, text="Net revenue is 5.", **fields):
    given = {"question": "?", "model": "m", "outcome": Outcome.COMPLETED, "check": Check()}
    return Transcript(**given | {"final_text": text, "tool_calls": list(calls)} | fields)


def call(payload, name="run_metric_query", given=None, **fields):
    result = payload if isinstance(payload, str) else json.dumps(payload)
    return ToolCall(name=name, input=given or {}, result=result, **fields)


def test_a_warning_and_a_label_are_shown_when_the_answer_leaves_them_out():
    warned = SQL | {"warnings": [{"code": "days_missing", "message": "No clicks on 3 days."}]}
    shown = view.answer(transcript(call(METRIC), call(warned, "run_sql")), [])
    assert shown["label"] == "uncertified"
    assert shown["warnings"] == ["No clicks on 3 days."]
    assert [step["certified"] for step in shown["steps"]] == [True, False]


def test_a_result_without_a_source_is_not_certified():
    shown = view.answer(transcript(call({"rows": [[1]], "columns": ["n"]})), [])
    assert shown["label"] == "uncertified"


def test_a_table_without_a_latest_day_says_that_it_is_not_known():
    [source] = view.answer(transcript(call(SQL, "run_sql")), [])["sources"]
    assert source == "core_metrics.revenue_events (how recent its data is isn't known)"


def test_no_query_gives_no_label():
    shown = view.answer(transcript(call({"terms": []}, "get_context")), [])
    assert (shown["label"], shown["warnings"]) == ("none", [])


def test_a_number_that_is_held_back_is_named():
    error = {"error": {"code": verdicts.FAILED, "message": "The latest data check failed."}}
    other = {"error": {"code": "unknown_metric", "message": "Not certified: mrr."}}
    calls = [call(e, is_error=True) for e in (error, other)]
    shown = view.answer(transcript(*calls), [])
    assert shown["warnings"] == ["A number was held back. The latest data check failed."]
    assert [step["error"] for step in shown["steps"]] == [
        "The latest data check failed.",
        "Not certified: mrr.",
    ]


def test_a_comparison_shows_both_periods_what_changed_most_and_the_sql_of_the_log():
    parts = [
        {"part": p, "before": 9, "after": 9 + c, "change": c}
        for p, c in (("a", 1), ("b", -4), ("c", 0), ("d", 3), ("e", -2))
    ]
    payload = {
        "source": SOURCE,
        "metric": "net_revenue",
        "periods": {
            "before": {"start": "2026-11-01", "end": "2026-11-07"},
            "after": {"start": "2026-11-08", "end": "2026-11-14"},
        },
        "total": {"before": 45, "after": 43, "change": -2},
        "by": {"revenue__org_name": {"parts": parts}},
    }
    given = {"metric": "net_revenue", "start": "2026-11-08", "end": "2026-11-14"}
    log = [
        {"tool": "compare_periods", "arguments": {"metric": "other"}, "sql": "SELECT 0"},
        {"tool": "compare_periods", "arguments": given, "sql": "SELECT 1; SELECT 2"},
    ]
    [step] = view.answer(transcript(call(payload, "compare_periods", given)), log)["steps"]
    total, movers = step["tables"]
    names = ["2026-11-01 to 2026-11-07", "2026-11-08 to 2026-11-14", "change"]
    assert total["columns"] == ["metric", *names]
    assert total["rows"] == [["net revenue", 45, 43, -2]]
    assert [row[1:] for row in movers["rows"]] == [
        ["b", 9, 5, -4],
        ["d", 9, 12, 3],
        ["e", 9, 7, -2],
    ]
    assert step["sql"] == "SELECT 1; SELECT 2"


def test_an_ab_test_shows_its_versions_and_differences_and_that_it_has_no_sql():
    versions = [{"variant": "a", "visitors": 5, "conversions": 3, "conversion_rate": 0.6}]
    against = [{"variant": "b", "baseline": "a", "absolute_lift": 0.1, "p_value": 0.6}]
    payload = {"source": SOURCE, "variants": versions, "comparisons": against}
    payload |= {"excluded_visitors": 1, "confidence_level": 0.95, "reason": "no_control"}
    [step] = view.answer(transcript(call(payload, "get_experiment_results")), [])["steps"]
    assert step["tables"][0]["rows"] == [["a", 5, 3, 0.6]]
    assert step["tables"][1]["rows"] == [["b", "a", 0.1, None, None, 0.6, None]]
    assert step["notes"] == [
        "Left out, as they saw more than one version: 1 visitor(s).",
        "The interval is at 95% confidence.",
        "No comparison: no control.",
    ]
    assert step["sql"] is None and "without its SQL" in step["no_sql"]


def test_a_result_that_was_too_long_says_so():
    shown = view.answer(transcript(call(f"{CUT_OFF[0]} ...", is_error=True)), [])
    assert "too long" in shown["steps"][0]["error"]
    # Claude got its start and can answer from it, so the label and the warnings still count.
    given = {"metrics": ["net_revenue"]}
    log = [{"tool": "run_metric_query", "arguments": given, "warnings": ["days_missing"]}]
    long = call(f"{CUT_OFF[0]} ...", given=given, is_error=True)
    shown = view.answer(transcript(long), log)
    assert (shown["label"], shown["sources"]) == ("certified", ["net_revenue"])
    assert "Queries net revenue" in shown["warnings"][0] and "days missing" in shown["warnings"][0]
    by_sql = call(f"{CUT_OFF[1]} ...", "run_sql", is_error=True)
    shown = view.answer(transcript(long, by_sql), [])
    assert shown["label"] == "uncertified" and len(shown["warnings"]) == 2


@pytest.mark.parametrize("rows", [[], [[None]]])
def test_a_result_without_rows_keeps_its_label_and_warnings(rows):
    nothing = METRIC | {
        "rows": rows,
        "warnings": [{"code": "nothing_found", "message": "Nothing."}],
    }
    shown = view.answer(transcript(call(nothing)), [])
    assert (shown["label"], shown["warnings"]) == ("certified", ["Nothing."])
    assert shown["steps"][0]["tables"][0]["rows"] == rows


def test_a_filter_is_said_in_the_step():
    where = [
        "{{ Dimension('revenue__org_name') }} = 'Acme Europe GmbH'",
        "{{ TimeDimension('x', 'day') }} > '1'",
    ]
    given = {"metrics": ["net_revenue"], "where": where, "start": "2026-11-01"}
    words = view.step("run_metric_query", given)
    assert words == (
        "Queries net revenue, 2026-11-01 to today, only where (revenue org name = "
        "'Acme Europe GmbH') and (x > '1')"
    )
    assert view.step("compare_periods", {"metric": "m", "where": "a = 1"}).endswith("where a = 1")


def test_the_platforms_own_error_is_shown_without_its_json():
    said = (
        'Error executing tool run_metric_query: {"error": {"code": "x", "message": "No such y."}}'
    )
    [step] = view.answer(transcript(call(said, is_error=True)), [])["steps"]
    assert step["error"] == "No such y."
    [step] = view.answer(transcript(call("Broken {", is_error=True)), [])["steps"]
    assert step["error"] == "Broken {"


def test_months_come_in_order_unless_an_order_was_asked_for():
    rows = {"columns": ["metric_time__month", "n"], "rows": [["2026-11-01", 1], ["2026-10-01", 2]]}
    for given, first in (({}, "2026-10-01"), ({"order_by": ["-n"]}, "2026-11-01")):
        [step] = view.answer(transcript(call(METRIC | rows, given=given)), [])["steps"]
        assert step["tables"][0]["rows"][0][0] == first


@pytest.mark.parametrize(
    ("fields", "said"),
    [
        ({"outcome": "error", "error": "UsageLimit: You've hit it", "usage_limit": True}, "limit"),
        (
            {
                "outcome": "error",
                "error": 'ClaudeError: the MCP server failed: {"error": {"code": '
                '"no_graph", "message": "Run `make graph`."}}',
            },
            "There is no answer. Run `make graph`.",
        ),
        ({"outcome": "max_turns"}, "more steps"),
        ({"outcome": "model_refusal"}, "declined"),
        ({"stop_reason": "max_tokens"}, "cut off"),
        ({"check": Check(failed="gave up: no label")}, "did not pass the check"),
    ],
)
def test_what_went_wrong_is_said(fields, said):
    shown = view.answer(transcript(**fields), [])
    assert said in shown["problem"]
    assert bool(shown["text"]) == (fields.get("outcome") is None)


def test_going_over_to_paid_credits_says_that_it_may_be_billed():
    error = "UsageLimit: the plan's limit is used up, and going on would be billed to your usage credits"
    shown = view.answer(transcript(outcome="error", error=error, usage_limit=True), [])
    assert "may be billed" in shown["problem"]


def test_markdown_becomes_a_fixed_list_of_elements_and_html_stays_text():
    given = """## Net **revenue**
It was `5` EUR,
<script>alert(1)</script> [a link](http://evil.example)

- one
- **two**
  goes on

1. first

| month | EUR |
|---|---:|
| Nov | **5** |

```sql
SELECT '**'
```"""
    assert view.markdown(given) == [
        ["h3", ["Net ", ["strong", ["revenue"]]]],
        ["p", ["It was ", ["code", ["5"]], " EUR,", " ",
               "<script>alert(1)</script> [a link](http://evil.example)"]],
        ["ul", [["li", ["one"]], ["li", [["strong", ["two"]], " ", "goes on"]]]],
        ["ol", [["li", ["first"]]]],
        ["table", [
            ["tr", [["th", ["month"]], ["th", ["EUR"]]]],
            ["tr", [["td", ["Nov"]], ["td", [["strong", ["5"]]]]]],
        ]],
        ["pre", ["SELECT '**'"]],
    ]  # fmt: skip


@pytest.mark.parametrize("text", ["", "**", "```", "|", "| a |\n|---|", "- ", "#", "`", "|---|\n|"])
def test_unfinished_markdown_does_not_break(text):
    json.dumps(view.markdown(text))
