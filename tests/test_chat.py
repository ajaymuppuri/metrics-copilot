"""`make chat` and its log of what each question used, without Claude Code or a model."""

import json
import stat
import sys
import urllib.error
import urllib.request
from pathlib import Path

import pytest
from agents import chat, usage
from evals.claude import Server

ADDRESS, ANSWER = "someone@example.invalid", "It is 5."
SERVER = Server(command="python", args=["server.py"])


def event(name, prompt="p", second=0, /, **values):
    """In the shape Claude Code 2.1.358 sent, where numbers come as numbers or as text."""
    values |= {"event.name": name, "event.timestamp": f"2026-12-30T12:00:{second:02}.500Z"}
    values |= {"session.id": "s", "user.email": ADDRESS, "user.id": "u"}
    if prompt:
        values["prompt.id"] = prompt

    def typed(value):
        kind = {int: "intValue", float: "doubleValue"}.get(type(value), "stringValue")
        return {kind: value}

    return {"attributes": [{"key": k, "value": typed(v)} for k, v in values.items()]}


def request(prompt="p", second=1, model="claude-sonnet-5-6", cost=0.01, **values):
    tokens = {"input_tokens": 10, "output_tokens": "5", "cache_read_tokens": 100}
    tokens |= {"cache_creation_tokens": 20}
    given = tokens | {"model": model, "cost_usd": cost} | values
    return event("api_request", prompt, second, **given)


def body(*events):
    return {"resourceLogs": [{"resource": {}, "scopeLogs": [{"logRecords": list(events)}]}]}


def one_question(prompt="p"):
    return [
        event("user_prompt", prompt, 0, prompt_length="12", prompt="<REDACTED>"),
        request(prompt, 1),
        event("tool_result", prompt, 2, tool_name="mcp_tool", tool_input=ANSWER),
        request(prompt, 3, cost="0.02"),
        event("assistant_response", prompt, 4, response=ANSWER),
    ]


@pytest.fixture
def log(tmp_path):
    return chat.Log("single", tmp_path)


def test_a_question_is_one_line_with_its_sums(log):
    for part in one_question():  # telemetry comes in pieces
        log.add(body(part))
    [line] = log.lines()
    assert line.pop("day") in ("2026-12-29", "2026-12-30", "2026-12-31")  # the machine's own
    assert line == {
        "time": "2026-12-30T12:00:00.500+00:00",
        "setup": "single",
        "models": ["claude-sonnet-5-6"],
        "requests": 2,
        "tool_calls": 1,
        "tokens": {"input": 20, "output": 10, "cache_read": 200, "cache_write": 40},
        "cost_usd": 0.03,
        "seconds": 4.0,
        "sent_back": 0,
        "plan": None,
    }


def test_no_text_address_or_id_is_kept(log):
    log.add(body(*one_question("the-prompt")))
    kept = json.dumps(log.lines())
    assert not any(word in kept for word in (ADDRESS, ANSWER, "REDACTED", "the-prompt", "mcp_tool"))


def test_a_late_request_still_counts_for_its_own_question(log):
    title = request("a", 9, model="claude-haiku-5-5", cost=0.001)
    log.add(body(*one_question("a"), *one_question("b"), title))
    first, second = log.lines()
    assert (first["requests"], first["cost_usd"]) == (3, 0.031)
    assert first["models"] == ["claude-haiku-5-5", "claude-sonnet-5-6"]
    assert first["seconds"] == 4.0  # to the answer, not to the last request
    assert (second["requests"], second["cost_usd"]) == (2, 0.03)


def test_a_broken_event_costs_only_itself(log):
    broken = [{"attributes": None}, {}, request(cost="much"), event("api_request")]
    log.add(body(*broken, *one_question()))
    [line] = log.lines()
    assert (line["requests"], line["cost_usd"], line["tokens"]["input"]) == (2, 0.03, 20)


def test_what_is_not_about_a_question_makes_no_line(log):
    log.add(body(request(prompt=None), event("plugin_loaded"), event("user_prompt", "unasked")))
    assert log.lines() == []


def test_the_check_and_the_plan_are_in_the_line(log, tmp_path):
    (tmp_path / "notes").mkdir()
    said = [{"source": {}}, {"verdict": "sent back"}, {"verdict": "ok"}]
    notes = "".join(json.dumps(line) + "\n" for line in said)
    (tmp_path / "notes" / "s.p.jsonl").write_text(notes)
    (tmp_path / "plan.json").write_text('{"five_hour": 8, "seven_day": 2.5}')
    log.add(body(*one_question()))
    [line] = log.lines()
    assert (line["sent_back"], line["plan"]) == (1, {"five_hour": 8, "seven_day": 2.5})


@pytest.mark.parametrize("note", ["not json", "[]"])
def test_notes_that_cannot_be_read_cost_only_their_own_number(log, tmp_path, note):
    (tmp_path / "notes").mkdir()
    (tmp_path / "notes" / "s.p.jsonl").write_text(note)
    log.add(body(*one_question()))
    [line] = log.lines()
    assert (line["sent_back"], line["requests"]) == (None, 2)


def post(address, data):
    call = urllib.request.Request(f"{address}/v1/logs", data, {"Content-Type": "application/json"})
    with urllib.request.urlopen(call, timeout=5) as answer:
        return answer.status


def test_the_receiver_listens_on_this_machine_only_and_outlives_nonsense(log):
    with chat.receiver(log) as address:
        assert address.startswith("http://127.0.0.1:")
        with pytest.raises(urllib.error.HTTPError, match="400"):
            post(address, b"not json")
        assert post(address, json.dumps(body(*one_question())).encode()) == 200
        with chat.receiver(chat.Log("single", Path())) as other:  # a second chat
            assert other != address
    assert len(log.lines()) == 1
    with pytest.raises(urllib.error.URLError):
        post(address, b"{}")


def test_the_shells_telemetry_settings_are_not_passed_on(monkeypatch):
    monkeypatch.setenv("OTEL_LOG_USER_PROMPTS", "1")
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_HEADERS", "secret")
    monkeypatch.setenv("OTEL_METRICS_EXPORTER", "otlp")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "a-key")
    tracing = ["BETA_TRACING_ENDPOINT", "ENABLE_BETA_TRACING_DETAILED"]
    tracing += ["ENABLE_ENHANCED_TELEMETRY_BETA"]
    for name in tracing:
        monkeypatch.setenv(name, "http://elsewhere.invalid")
    given = chat.environment("http://127.0.0.1:1")
    assert {name for name in given if name.startswith("OTEL_")} == {
        "OTEL_LOGS_EXPORTER",
        "OTEL_EXPORTER_OTLP_PROTOCOL",
        "OTEL_EXPORTER_OTLP_ENDPOINT",
        "OTEL_LOGS_EXPORT_INTERVAL",
    }
    assert given["OTEL_EXPORTER_OTLP_ENDPOINT"] == "http://127.0.0.1:1"
    assert not {"ANTHROPIC_API_KEY", *tracing} & given.keys()


@pytest.mark.parametrize(("setup", "hooks"), [("single", False), ("checked", True)])
def test_claude_gets_the_servers_tools_and_no_others(tmp_path, setup, hooks):
    args = chat.arguments(SERVER, setup, tmp_path)
    assert args[args.index("--tools") + 1] == ""
    assert args[args.index("--setting-sources") + 1] == ""
    assert args[args.index("--allowedTools") + 1] == "mcp__data"
    assert "--strict-mcp-config" in args and "-p" not in args
    settings = json.loads(args[args.index("--settings") + 1])
    assert ("hooks" in settings) == hooks
    assert "plan.json" in settings["statusLine"]["command"]


FAKE = """#!{python}
import json, os, sys, urllib.request
body = {body!r}
address = os.environ["OTEL_EXPORTER_OTLP_ENDPOINT"] + "/v1/logs"
urllib.request.urlopen(urllib.request.Request(address, body.encode()))
sys.exit(3)
"""


@pytest.fixture
def fake(tmp_path, monkeypatch):
    """A `claude` that answers one question and ends."""
    command = tmp_path / "claude"
    text = json.dumps(body(*one_question()))
    command.write_text(FAKE.format(python=sys.executable, body=text))
    command.chmod(0o755)
    monkeypatch.setattr(chat.claude, "COMMAND", str(command))
    monkeypatch.setattr(chat, "WORK", tmp_path / "chat")
    monkeypatch.setattr(chat, "USAGE", tmp_path / "data" / "usage.jsonl")
    monkeypatch.setattr(chat.signal, "signal", lambda *_: None)


def test_a_chat_adds_its_questions_when_it_ends(fake, capsys):
    assert [chat.run(SERVER, "single"), chat.run(SERVER, "checked")] == [3, 3]
    lines = [json.loads(line) for line in chat.USAGE.read_text().splitlines()]
    assert [line["setup"] for line in lines] == ["single", "checked"]
    assert stat.S_IMODE(chat.USAGE.stat().st_mode) == 0o600
    assert "1 question(s) logged" in capsys.readouterr().out


def test_a_log_that_cannot_be_written_is_said(fake, capsys):
    chat.USAGE.mkdir(parents=True)
    assert chat.run(SERVER, "single") == 3
    assert "Couldn't write" in capsys.readouterr().err


def test_a_wrong_setup_does_not_start():
    with pytest.raises(SystemExit, match="not 'split'"):
        chat.main(Path(), "split", "")


def test_the_status_line_shows_and_keeps_the_plans_use(tmp_path):
    file = tmp_path / "plan.json"
    limits = {"five_hour": {"used_percentage": 8.4}, "seven_day": {"used_percentage": 2}}
    said = usage.status({"rate_limits": limits, "cost": {"total_cost_usd": 0.123}}, file)
    assert said == "5-hour limit 8% | weekly limit 2% | this chat $0.12 at API prices"
    assert json.loads(file.read_text()) == {"five_hour": 8.4, "seven_day": 2}
    assert usage.status({}, file) == ""  # before the first answer
    assert json.loads(file.read_text()) == {"five_hour": None, "seven_day": None}


def used(day, setup, cost, sent_back=0):
    tokens = {"input": 100, "output": 20}
    given = {"day": day, "setup": setup, "cost_usd": cost, "tokens": tokens}
    return given | {"seconds": 4.0, "tool_calls": 2, "sent_back": sent_back}


def test_usage_sums_up_per_day_and_setup(tmp_path, capsys):
    file = tmp_path / "usage.jsonl"
    lines = [used("2026-12-31", "checked", 0.05, 1), used("2026-12-30", "single", 0.01)]
    lines += [used("2026-12-30", "single", 0.03), used("2026-12-30", "single", 0.08)]
    file.write_text("".join(json.dumps(line) + "\n" for line in lines))
    usage.main("summary", file)
    rows = [line.split() for line in capsys.readouterr().out.splitlines()[1:3]]
    assert rows == [
        ["2026-12-30", "single", "3", "0.12", "0.0300", "120", "4.0", "2", "0"],
        ["2026-12-31", "checked", "1", "0.05", "0.0500", "120", "4.0", "2", "1"],
    ]


def test_usage_without_a_chat_says_what_to_do(tmp_path):
    with pytest.raises(SystemExit, match="make chat"):
        usage.main("summary", tmp_path / "usage.jsonl")
