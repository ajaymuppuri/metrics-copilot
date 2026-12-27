"""How `claude -p` is run, with a stand-in for it on the PATH."""

import asyncio
import json
from pathlib import Path

import pytest
from fake_claude import init, rate_limit, request, result, text
from pydantic import BaseModel

from evals import claude

SERVER = claude.Server(command="python", args=["server.py"], env={"METRICS_DATA_DIR": "/lake"})


def run(**options):
    fields = {"model": "claude-sonnet-5-6", "effort": "medium", "system": "Today."} | options
    return asyncio.run(claude.run("-- What did we make?", **fields))


def option(args, name):
    return args[args.index(name) + 1]


def test_the_call_carries_nothing_of_this_machine(fake_claude):
    fake_claude.replies([result()])
    run(server=SERVER)

    [call] = fake_claude.calls
    args = call["args"]
    assert args[0] == "-p" and "--bare" not in args  # which would ignore the plan's sign-in
    assert option(args, "--output-format") == "stream-json"
    assert (option(args, "--model"), option(args, "--effort")) == ("claude-sonnet-5-6", "medium")
    assert option(args, "--system-prompt") == "Today."
    assert (option(args, "--tools"), option(args, "--setting-sources")) == ("", "")
    assert option(args, "--permission-mode") == "dontAsk"
    assert {"--strict-mcp-config", "--no-session-persistence", "--disable-slash-commands"} <= set(
        args
    )
    assert json.loads(option(args, "--mcp-config")) == {
        "mcpServers": {
            "data": {
                "type": "stdio",
                "command": "python",
                "args": ["server.py"],
                "env": {"METRICS_DATA_DIR": "/lake"},
                "alwaysLoad": True,
            }
        }
    }
    assert option(args, "--allowedTools") == "mcp__data"
    assert call["prompt"] == "-- What did we make?"
    assert call["files"] == [] and call["cwd"] != str(Path.cwd())
    assert not Path(call["cwd"]).exists()


def test_no_key_and_no_provider_setting_reaches_claude(fake_claude, monkeypatch):
    dropped = [
        "ANTHROPIC_API_KEY",
        "ANTHROPIC_AUTH_TOKEN",
        "ANTHROPIC_BASE_URL",
        "ANTHROPIC_MODEL",
        "ANTHROPIC_PROFILE",
        "CLAUDE_CODE_OAUTH_TOKEN",
        "CLAUDE_CODE_USE_BEDROCK",
        "CLAUDE_CODE_USE_VERTEX",
        "CLAUDE_CODE_EFFORT_LEVEL",
        "CLAUDE_CODE_SIMPLE",
        "CLAUDECODE",
        "MAX_THINKING_TOKENS",
    ]
    for name in dropped:
        monkeypatch.setenv(name, "from-the-shell")
    monkeypatch.setenv("ENABLE_TOOL_SEARCH", "true")
    monkeypatch.setenv("HTTPS_PROXY", "http://proxy")
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", "/the/users/own")
    fake_claude.replies([result()])
    run()

    env = fake_claude.calls[0]["env"]
    assert not set(dropped) & set(env)
    assert env["ENABLE_TOOL_SEARCH"] == "false"
    assert env["CLAUDE_CODE_DISABLE_CLAUDE_MDS"] == "1"
    assert env["HTTPS_PROXY"] == "http://proxy"
    assert env["CLAUDE_CONFIG_DIR"] == "/the/users/own"  # where the sign-in is


def test_every_event_is_seen_and_the_result_returned(fake_claude):
    seen = []
    fake_claude.replies([*request(text("5 EUR.")), "a warning on stderr", result(result="5 EUR.")])
    assert run(on_event=seen.append)["result"] == "5 EUR."
    assert [e["type"] for e in seen] == ["system", *["stream_event", "assistant"]] + [
        "stream_event",
        "stream_event",
        "result",
    ]


@pytest.mark.parametrize(
    ("start", "options", "message"),
    [
        ({"source": "ANTHROPIC_API_KEY"}, {}, "would use an API key"),
        ({"status": "failed"}, {"server": SERVER}, "MCP servers are {'data': 'failed'}"),
        ({"status": "pending"}, {"server": SERVER}, "MCP servers are"),
    ],
)
def test_a_wrong_start_stops_the_call(fake_claude, start, options, message):
    args = ["--mcp-config", json.dumps({"mcpServers": {"data": {}}})] if options else []
    fake_claude.replies([init(args, **start), {"sleep": 60}, result()])
    with pytest.raises(claude.ClaudeError, match=message):
        run(**options)


@pytest.mark.parametrize(
    ("fields", "message"),
    [
        ({"tools": ["Bash"]}, "tools of its own: Bash"),
        ({"mcp_servers": [{"name": "other", "status": "connected"}]}, "MCP servers are"),
    ],
)
def test_a_tool_or_server_of_the_machine_stops_the_call(fake_claude, fields, message):
    fake_claude.replies([init([]) | fields, result()])
    with pytest.raises(claude.ClaudeError, match=message):
        run()


def test_a_call_that_hangs_is_stopped(fake_claude):
    fake_claude.replies([{"sleep": 60}])
    with pytest.raises(claude.ClaudeError, match="stopped after 2 seconds"):
        run(timeout=2)


def test_no_result_is_an_error_with_what_stderr_said(fake_claude):
    fake_claude.replies(["error: unknown option '--effort'"])
    with pytest.raises(claude.ClaudeError, match="without a result.*unknown option"):
        run()


HIT = "You've hit your 5-hour limit · resets 8am (UTC)"


@pytest.mark.parametrize(
    "events",
    [
        [rate_limit(), result(is_error=True, result=HIT)],
        [rate_limit(), result(is_error=True, result="API Error: Request rejected (429)")],
        [result(is_error=True, result=HIT)],
    ],
)
def test_a_usage_limit_is_its_own_error(fake_claude, events):
    fake_claude.replies(events)
    with pytest.raises(claude.UsageLimit):
        run()


def test_going_on_on_usage_credits_is_stopped_as_a_usage_limit(fake_claude):
    on_credits = rate_limit("rejected", isUsingOverage=True)
    fake_claude.replies([on_credits, {"sleep": 60}, result(result="5 EUR.")])
    with pytest.raises(claude.UsageLimit, match="usage credits"):
        run()


def test_a_limit_warning_or_another_failure_is_not_a_usage_limit(fake_claude):
    overloaded = result(is_error=True, result="API Error: 529 Overloaded")
    fake_claude.replies([rate_limit("allowed_warning"), overloaded])
    assert run()["result"] == "API Error: 529 Overloaded"


@pytest.mark.parametrize(
    "status",
    [
        {"loggedIn": False, "authMethod": "none"},
        {"loggedIn": True, "authMethod": "api_key"},
        {"loggedIn": True, "authMethod": "oauth_token"},  # an `ant auth login` profile's too
        {"loggedIn": True, "authMethod": "api_key_helper"},
        {"loggedIn": True, "authMethod": "third_party"},
    ],
)
def test_only_a_plans_sign_in_is_ready(fake_claude, status):
    fake_claude.status(**status)
    with pytest.raises(claude.ClaudeError, match="isn't signed in with a Claude plan"):
        claude.check_ready()


def test_a_plan_is_ready_and_gives_the_accounts_address(fake_claude):
    fake_claude.status(loggedIn=True, authMethod="claude.ai", email="someone@example.invalid")
    assert claude.check_ready() == "someone@example.invalid"


def test_an_ant_profile_is_out_of_reach_of_the_check_and_the_call(fake_claude, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_CONFIG_DIR", "/the/users/profiles")
    fake_claude.replies([result()])
    run()

    folder = fake_claude.calls[0]["env"]["ANTHROPIC_CONFIG_DIR"]
    assert folder == claude.environment()["ANTHROPIC_CONFIG_DIR"] != "/the/users/profiles"
    assert not Path(folder).exists()


def test_a_missing_claude_is_said(monkeypatch, tmp_path):
    monkeypatch.setenv("PATH", str(tmp_path))
    with pytest.raises(claude.ClaudeError, match="isn't installed"):
        claude.check_ready()


class Reply(BaseModel):
    words: str


def ask():
    return claude.structured("q", Reply, system="s", model="claude-opus-5-6", effort="medium")


def test_a_structured_reply_is_asked_for_by_schema(fake_claude):
    done = result(stop_reason="tool_use", structured_output={"words": "yes"})
    fake_claude.replies([done])
    assert ask() == (Reply(words="yes"), "")
    args = fake_claude.calls[0]["args"]
    assert json.loads(option(args, "--json-schema")) == Reply.model_json_schema()
    assert "--mcp-config" not in args and option(args, "--tools") == ""


@pytest.mark.parametrize(
    "done",
    [
        result(structured_output={"other": 1}),
        result(),
        result(is_error=True, stop_reason="refusal", result="API Error: flagged"),
        result("error_max_structured_output_retries"),
    ],
)
def test_no_reply_in_that_shape_says_why(fake_claude, done):
    fake_claude.replies([done])
    reply, problem = ask()
    assert reply is None and problem


def test_a_failed_structured_call_raises(fake_claude):
    fake_claude.replies([result(is_error=True, result="API Error: 500", stop_reason=None)])
    with pytest.raises(claude.ClaudeError, match="API Error: 500"):
        ask()
