"""The web page's server and what it shows (ADR-0045), with a stand-in for `claude`."""

import asyncio
import datetime as dt
import http.client
import json
import os
import signal
import subprocess
import sys
import threading
import time
import uuid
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
from web.server import FORGOTTEN, HEADERS, MAX_BODY, NOTE, Asker, Page, collect_ended
from web.threads import Threads

LINE = check.LINE.format("core_metrics.revenue_events")
SOURCE = {"certified": True, "metrics": ["net_revenue"], "tables": ["core_metrics.daily_revenue"]}
BY_SQL = {"certified": False, "label": "uncertified", "tables": ["core_metrics.revenue_events"]}
UP_TO = {"core_metrics.daily_revenue": "2026-12-31"}
ROWS = {"columns": ["net_revenue"], "rows": [[5]], "truncated": False, "sql": "SELECT 5"}
METRIC = {"source": SOURCE, "data_up_to": UP_TO, "warnings": []} | ROWS
SQL = {"source": BY_SQL, "data_up_to": {}, "warnings": []} | ROWS

# A `claude` that asks for one result, logs it as the copilot's server does, and has it checked. It
# keeps the conversation as the real one does (tests/test_resume.py), with what it used in all.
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
    kept = pathlib.Path(os.environ["CLAUDE_CONFIG_DIR"], "projects", "work")
    kept.mkdir(parents=True, exist_ok=True)
    before = option(args, "--resume")
    turns = (json.loads((kept / (before + ".jsonl")).read_text()) if before else []) + [prompt]
    (kept / (option(args, "--session-id") + ".jsonl")).write_text(json.dumps(turns))
    (kept / option(args, "--session-id") / "tool-results").mkdir(parents=True)
    yield init(args)
    yield from request(use("run_metric_query", {{"metrics": ["net_revenue"]}}), stop="tool_use")
    yield tool_result("toolu_1", {result!r})
    time.sleep({sleep})
    lines = [{{"source": {{}}}}, *{verdicts!r}]
    (notes / "s.p.jsonl").write_text("".join(json.dumps(x) + chr(10) for x in lines))
    yield from {answers}
    used = model_usage(input=1000 * len(turns), output=20 * len(turns))
    yield result(modelUsage=used, total_cost_usd=0.003 * len(turns))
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
def page(fake_claude, tmp_path, monkeypatch):
    monkeypatch.setenv("COPILOT_QUERY_LOG", str(tmp_path / "queries.jsonl"))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "claude"))
    server = Server(command="python", args=["server.py"], env={"COPILOT_USER": "keeper"})
    threads = Threads(tmp_path / "threads", "keeper")
    asker = Asker(server, tmp_path / "logs", threads, tmp_path / "work", tmp_path / "usage.jsonl")
    page = Page(asker)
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


def ask(page, question="How much?", thread=None):
    body = json.dumps({"question": question, "thread": thread}).encode()
    with sent(page, body=body) as reply:
        assert reply.status == 200
        said = [json.loads(line) for line in reply if b'"alive"' not in line]
    free(page)
    return said


def free(page):
    """It answers just before it is free for the next question."""
    wait_for(lambda: not page.asker.busy.locked())


def get(page, path, status=200, **body):
    with sent(page, path, body=json.dumps(body).encode()) as reply:
        assert reply.status == status
        return json.loads(reply.read())


def kept(tmp_path):
    """The conversations in Claude Code's folder."""
    found = (tmp_path / "claude").glob("projects/*/*")
    return sorted({path.name.removesuffix(".jsonl") for path in found})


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
@pytest.mark.parametrize("path", ["/ask", "/stop", "/threads", "/thread", "/delete"])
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
            body = body.replace("http://www.w3.org/2000/svg", "")  # a name, not an address
            assert "//" not in body.replace("// ", "") and "innerHTML" not in body
    for path in ("/ask", "/stop", "/threads", "/thread", "/../server.py", "/server.py"):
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
        ({"body": b'{"question": "And?", "thread": "../threads/x"}'}, 404),
        ({"body": b'{"question": "And?", "thread": 5}'}, 404),
        ({"path": "/thread", "body": b'{"thread": "../usage"}'}, 404),
        ({"path": "/delete", "body": b"{}"}, 404),
    ],
)
def test_a_wrong_request_asks_nothing(page, scripted, fake_claude, options, status):
    with sent(page, **options) as reply:
        assert reply.status == status
    assert fake_claude.calls == []
    wait_for(lambda: not page.asker.busy.locked())  # it answers just before it is free


def test_a_follow_up_goes_on_with_its_thread_which_is_saved(page, scripted, fake_claude, tmp_path):
    first = ask(page, "What was our revenue?")[-1]
    second = ask(page, "net", first["thread"])[-1]
    assert second["thread"] == first["thread"]
    one, two = (call["args"] for call in fake_claude.calls)
    made = [args[args.index("--session-id") + 1] for args in (one, two)]
    assert "--resume" not in one and "--no-session-persistence" not in one
    assert two[two.index("--resume") + 1] == made[0] and "--fork-session" in two
    assert {call["cwd"] for call in fake_claude.calls} == {str((tmp_path / "work").resolve())}
    # Each answer has its own steps, tokens and cost, and only the newest copy is kept.
    assert [(len(a["steps"]), a["tokens"]) for a in (first, second)] == [(1, 1020), (1, 1020)]
    assert second["cost_usd"] == pytest.approx(0.003)
    assert [x["cost_usd"] for x in lines(tmp_path / "usage.jsonl")] == [0.003, 0.003]
    assert kept(tmp_path) == [made[1]]

    other = ask(page, "Something else")[-1]
    assert other["thread"] != first["thread"]
    # As after a restart: the page reads it from the disk.
    found = Threads(tmp_path / "threads", "keeper").list()
    assert {thread["title"] for thread in found} == {"What was our revenue?", "Something else"}
    opened = get(page, "/thread", thread=first["thread"])
    assert opened["notice"] == ""
    assert [turn["question"] for turn in opened["turns"]] == ["What was our revenue?", "net"]
    assert opened["turns"][0]["shown"].items() <= first.items()


def test_another_chart_of_the_last_numbers_needs_no_claude(page, scripted, fake_claude, tmp_path):
    parts = [["DE", 9], ["US", 5]]
    given = METRIC | {"columns": ["country", "net_revenue"], "rows": parts}
    scripted(given=given)
    page.asker.additive = {"net_revenue"}
    thread = ask(page)[-1]["thread"]
    calls = len(fake_claude.calls)
    (tmp_path / "claude" / "projects").rename(tmp_path / "old")  # also if Claude Code forgot it
    [pie] = ask(page, "Why wasn't this a pie chart?", thread)
    assert (pie["type"], pie["question"], pie["turns"]) == ("redrawn", "How much?", 2)
    [step] = pie["steps"]
    assert step["tables"][0]["charts"][0]["pies"][0]["values"] == [9, 5]
    assert (step["certified"], step["tables"][0]["rows"]) == (True, parts)
    [bars] = ask(page, "and as bars", thread)
    assert bars["steps"][0]["tables"][0]["charts"][0]["kind"] == "bars"
    assert len(fake_claude.calls) == calls
    # Opened again it is the same, and only the question is saved.
    shown = [turn["shown"] for turn in get(page, "/thread", thread=thread)["turns"]]
    assert shown[1]["steps"] == pie["steps"] and shown[2]["steps"] == bars["steps"]
    assert page.asker.threads.get(thread)["turns"][1]["shown"] == {"type": "redrawn"}


def test_claude_is_told_that_the_page_draws_the_charts(page, scripted, fake_claude):
    # Without numbers before it, it is a question for Claude.
    assert ask(page, "Show that as a pie")[-1]["type"] == "answer"
    # With the question, as a conversation that goes on keeps its first system prompt.
    [call] = [call for call in fake_claude.calls if "--system-prompt" in call["args"]]
    assert NOTE in call["prompt"] and call["prompt"].endswith("\n\nShow that as a pie")
    assert NOTE not in str(call["args"])


def test_an_answer_without_a_query_gets_the_chart_asked_for(page):
    table = {"title": "", "columns": ["country", "net_revenue"], "rows": [["DE", 9], ["US", 5]]}
    step = {"words": "w", "certified": True, "warnings": [], "notes": [], "tables": [table]}
    bare = {"type": "answer", "problem": "", "steps": []}
    turns = [{"question": "Revenue by country?", "shown": bare | {"steps": [step]}}]
    for asked, shown, pie in (
        ("And a pie of that, prettier?", bare, True),
        ("And a pie of MRR?", bare | {"steps": [{"words": "Looks up"}]}, False),
        ("What does it count?", bare, False),
        ("As a pie, prettier", bare | {"problem": "Stopped."}, False),
    ):
        found = view.drawn([*turns, {"question": asked, "shown": shown}], {"net_revenue"})[1]
        assert ("redrawn" in found) is pie
        if pie:
            assert found["redrawn"]["question"] == "Revenue by country?"
            [drawn] = found["redrawn"]["steps"]
            assert drawn["tables"][0]["charts"][0]["kind"] == "pies"


def test_a_deleted_thread_is_gone_here_and_at_claude_code(page, scripted, tmp_path):
    first, second = ask(page, "One")[-1], ask(page, "Two")[-1]
    get(page, "/delete", thread=first["thread"])
    assert [thread["title"] for thread in get(page, "/threads")["threads"]] == ["Two"]
    assert len(kept(tmp_path)) == 1
    get(page, "/thread", 404, thread=first["thread"])
    get(page, "/delete", thread=second["thread"])
    assert kept(tmp_path) == [] and list((tmp_path / "threads").iterdir()) == []


def test_a_thread_that_claude_code_deleted_can_still_be_read(page, scripted, fake_claude, tmp_path):
    thread = ask(page)[-1]["thread"]
    [name] = kept(tmp_path)
    (tmp_path / "claude" / "projects" / "work" / name / "tool-results").rmdir()
    (tmp_path / "claude" / "projects" / "work" / name).rmdir()
    (tmp_path / "claude" / "projects" / "work" / f"{name}.jsonl").unlink()
    opened = get(page, "/thread", thread=thread)
    assert opened["notice"] == FORGOTTEN and len(opened["turns"]) == 1
    assert get(page, "/ask", 409, question="And?", thread=thread)["message"] == FORGOTTEN
    assert len(fake_claude.calls) == 1
    free(page)


def test_a_question_without_an_answer_is_shown_but_not_gone_on_from(
    page, scripted, fake_claude, tmp_path
):
    scripted(sleep=30)
    with sent(page) as reply:  # the first one is stopped
        reply.readline()
        page.asker.stop()
        thread = json.loads(reply.read().splitlines()[-1])["thread"]
    wait_for(lambda: not page.asker.busy.locked())
    assert kept(tmp_path) == []
    scripted()
    ask(page, "Again", thread)
    answered = kept(tmp_path)
    scripted("[result('error_max_turns')]\n    return")
    failed = ask(page, "Too hard", thread)[-1]
    assert failed["problem"] and not failed["remembered"]
    assert kept(tmp_path) == answered
    scripted()
    last = ask(page, "Easier", thread)[-1]
    assert last["tokens"] == 1020
    resumed = [
        call["args"][call["args"].index("--resume") + 1] if "--resume" in call["args"] else None
        for call in fake_claude.calls
    ]
    assert resumed == [None, None, *answered, *answered]
    turns = get(page, "/thread", thread=thread)["turns"]
    assert [turn["shown"]["type"] for turn in turns] == ["stopped", "answer", "answer", "answer"]


def test_closing_the_page_keeps_the_question_in_its_thread(page, scripted, tmp_path):
    scripted(sleep=30)
    with sent(page) as reply:
        reply.readline()
    wait_for(lambda: not page.asker.busy.locked())
    [thread] = get(page, "/threads")["threads"]
    [turn] = get(page, "/thread", thread=thread["id"])["turns"]
    assert turn["shown"]["type"] == "stopped" and kept(tmp_path) == []


def test_a_thread_isnt_deleted_while_a_question_runs(page, scripted):
    thread = ask(page)[-1]["thread"]
    scripted(sleep=30)
    with sent(page) as reply:
        reply.readline()
        get(page, "/delete", 409, thread=thread)
    wait_for(lambda: not page.asker.busy.locked())


def test_another_users_threads_and_broken_files_are_not_listed(page, scripted, tmp_path):
    thread = ask(page)[-1]["thread"]
    (tmp_path / "threads" / f"{uuid.uuid4()}.json").write_text("{")
    (tmp_path / "threads" / "notes.json").write_text("[]")
    assert [one["id"] for one in get(page, "/threads")["threads"]] == [thread]
    other = Threads(tmp_path / "threads", "sales-user")
    assert other.list() == [] and other.get(thread) is None


# Not a new id on each run: every process of pytest-xdist has to collect the same tests.
NOBODYS = "3bff64b4-c759-4ebc-acf3-d770c05a61bb"


@pytest.mark.parametrize("session", ["*", "a", 5, "../../settings", "", None, NOBODYS])
def test_deleting_a_damaged_thread_leaves_claude_codes_other_files(tmp_path, monkeypatch, session):
    home = tmp_path / "claude"
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(home))
    others = [home / "settings.json", home / "projects" / "p" / f"{uuid.uuid4()}.jsonl"]
    others.append(home / "projects" / "p" / "5abc" / "x")
    others.append(home / "projects" / "p" / f"{session}-more.jsonl".replace("/", "-"))
    for file in others:
        file.parent.mkdir(parents=True, exist_ok=True)
        file.touch()
    threads = Threads(tmp_path / "threads")
    threads.delete(threads.new() | {"session": session})
    assert all(file.exists() for file in others)


def test_a_thread_whose_id_isnt_its_files_name_is_not_read(page, scripted, tmp_path):
    name = ask(page)[-1]["thread"]
    file = tmp_path / "threads" / f"{name}.json"
    assert file.stat().st_mode & 0o777 == 0o600
    thread = json.loads(file.read_text())
    for wrong in ({"id": "../usage"}, {"id": None}, {"turns": [{}]}, {"turns": [5]}):
        file.write_text(json.dumps(thread | wrong))
        assert get(page, "/threads")["threads"] == []
        get(page, "/delete", 404, thread=name)
    file.write_text(json.dumps({k: v for k, v in thread.items() if k != "id"}))
    assert get(page, "/threads")["threads"] == []


def test_an_answer_that_cant_be_saved_is_still_shown(page, scripted, tmp_path):
    first = ask(page)[-1]
    answered = kept(tmp_path)
    (tmp_path / "threads").chmod(0o500)
    try:
        last = ask(page, "And?", first["thread"])[-1]
    finally:
        (tmp_path / "threads").chmod(0o700)
    assert last["text"] and "couldn't be saved" in last["notice"] and not last["remembered"]
    assert (last["thread"], last["turns"]) == (first["thread"], 1)
    assert kept(tmp_path) == answered


def test_a_turn_of_another_server_isnt_lost(tmp_path):
    threads = Threads(tmp_path)
    one, asked = threads.new(), dt.datetime.now(dt.UTC)
    threads.add(one, "1", asked, {})
    two = threads.get(one["id"])
    threads.add(one, "2", asked, {})
    threads.add(two, "3", asked, {})
    assert [turn["question"] for turn in threads.get(one["id"])["turns"]] == ["1", "2", "3"]


@pytest.mark.parametrize("stopped", [False, True])
def test_of_two_servers_on_one_thread_the_first_answer_counts(
    page, scripted, tmp_path, monkeypatch, stopped
):
    thread = ask(page)[-1]["thread"]
    other = Asker(
        page.asker.server, tmp_path / "logs2", page.asker.threads, tmp_path / "work", tmp_path / "u"
    )
    answered = []

    def meanwhile():
        saved = other.threads.get(thread)
        other.ask("The other one's", saved, lambda _: None)
        answered.append(other.threads.get(thread)["session"])
        page.asker.stopped = stopped

    monkeypatch.setattr("web.server.claude.check_ready", lambda: None)
    real = page.asker._ask

    async def slow(*args):
        if stopped:
            await asyncio.to_thread(meanwhile)
            return await real(*args)
        mine = await real(*args)  # both have an answer, and the other one is saved first
        await asyncio.to_thread(meanwhile)
        return mine

    monkeypatch.setattr(page.asker, "_ask", slow)
    last = ask(page, "Mine", thread)[-1]
    assert (last["remembered"], last["turns"]) == (False, 3)
    [only] = kept(tmp_path)
    assert page.asker.threads.get(thread)["session"] == only and only in answered


def test_an_answer_says_when_it_rests_on_earlier_ones():
    asks = call({"terms": []}, "get_context")
    metric, by_sql = call(METRIC), call(SQL, "run_sql")

    def notes(*calls, earlier, warnings=()):
        known = [{"label": label, "warnings": warnings} for label in earlier]
        return view.answer(transcript(*calls), [], known)["earlier"]

    assert notes(asks, earlier=[]) == notes(asks, earlier=["none"]) == []
    [first, second] = notes(asks, earlier=["none", "uncertified", "certified"])
    assert "No query gave a number" in first and "may use uncertified figures" in second
    assert len(notes(asks, earlier=["certified"])) == 1
    assert len(notes(metric, earlier=["uncertified"])) == 1
    [only] = notes(metric, earlier=["certified"], warnings=["No clicks on 3 days."])
    assert "with the warnings it had there" in only
    assert notes(metric, earlier=["certified"]) == notes(by_sql, earlier=["uncertified"]) == []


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
        f"folder = Path({str(tmp_path)!r}); server.LOGS = folder / 'web';"
        "server.THREADS = folder / 'threads'; server.WORK = folder / 'work';"
    )
    if "METRICS_PLATFORM_DIR" not in env:
        code += (
            "server.find = lambda _: None; server.copilot.command = "
            "lambda *_, user: {'command': 'python', 'args': ['server.py'], 'env': {}};"
        )
    code += "server.main(Path(sys.argv[1]), sys.argv[2])"
    return subprocess.Popen(
        [sys.executable, "-c", code, str(deployment), user],
        env=os.environ
        | {"PYTHONPATH": str(packages), "CLAUDE_CONFIG_DIR": str(tmp_path / "claude")}
        | env,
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
        # The question is saved as a stopped one, and Claude Code keeps nothing of it.
        [thread] = Threads(tmp_path / "threads", "typo").list()
        assert thread["title"] == "How much?" and kept(tmp_path) == []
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
    free(page)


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
