"""The copilot's server without a platform, and the `SERVER=` choice. What it forwards is tested
on the connected lake, in the deployment's tests.
"""

import asyncio
import datetime as dt
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import duckdb
import pytest
from copilot import query_log
from copilot import server as copilot
from mcp import ClientSession, MCPError, StdioServerParameters, types
from mcp.client.stdio import stdio_client

from evals import claude

ROOT = Path(__file__).resolve().parents[1]


async def _ask(deployment, checkout):
    params = StdioServerParameters(
        command=sys.executable,
        args=[copilot.__file__, str(deployment)],
        env={
            "METRICS_PLATFORM_DIR": str(checkout),
            query_log.VARIABLE: str(checkout.parent / "queries.jsonl"),
        },
    )
    async with stdio_client(params) as streams, ClientSession(*streams) as session:
        instructions = (await session.initialize()).instructions
        tools = (await session.list_tools()).tools
        answers = [await session.call_tool(tool.name, {}) for tool in tools]
        return instructions, [tool.name for tool in tools], answers


def test_every_tool_says_what_to_run_when_the_platform_is_not_there(tmp_path):
    source = "repo: https://example.com/metrics\ncommit: abc\npath: x\nlake: data\ntables: []\n"
    (tmp_path / "source.yaml").write_text(source)
    instructions, names, answers = asyncio.run(_ask(tmp_path, tmp_path / "nowhere"))

    assert names == [*copilot.TOOLS, "compare_periods", "run_sql", "get_context"]
    assert "make connect" in instructions
    for answer in answers[:-1]:  # get_context needs only the graph
        assert answer.is_error
        [content] = answer.content
        error = json.loads(content.text)["error"]
        assert error["code"] == copilot.UNAVAILABLE
        assert "No metrics checkout" in error["message"]
        assert "Run `make install` and `make lake`" in error["message"]
    lines = [json.loads(line) for line in (tmp_path / "queries.jsonl").read_text().splitlines()]
    assert [line["tool"] for line in lines] == [*copilot.NUMBERS, "compare_periods", "run_sql"]
    assert {(line["status"], line["error"]) for line in lines} == {("failed", copilot.UNAVAILABLE)}


# The platform's server: it answers up to the request named in its argument, then hangs.
HANGS = """
import json, sys

for line in sys.stdin:
    request = json.loads(line)
    if request["method"] == sys.argv[1]:
        continue
    if request["method"] == "initialize":
        version = request["params"]["protocolVersion"]
        about = {"name": "fake", "version": "1"}
        result = {"protocolVersion": version, "capabilities": {"tools": {}}, "serverInfo": about}
    elif request["method"] == "tools/list":
        result = {"tools": [{"name": "list_metrics", "inputSchema": {"type": "object"}}]}
    else:
        continue
    print(json.dumps({"jsonrpc": "2.0", "id": request["id"], "result": result}), flush=True)
"""
# The copilot's server in front of it, with short limits.
IN_FRONT = """
import asyncio, sys
from pathlib import Path
from types import SimpleNamespace

from copilot import server
from copilot.profile import Profile
from mcp import StdioServerParameters

server.START_SECONDS, server.CALL_SECONDS = map(float, sys.argv[3:])
platform = SimpleNamespace(python=sys.executable, server=sys.argv[1], env=dict, stale_after={}, check_results=None, daily_rows=(), counting_changes=())
server.find = lambda deployment: platform
server.StdioServerParameters = lambda command, args, env: StdioServerParameters(
    command=command, args=[*args, sys.argv[2]]
)
asyncio.run(server.serve(Path(), Profile()))
"""


async def _ask_twice(tmp_path, hangs_at, *limits):
    (tmp_path / "platform.py").write_text(HANGS)
    params = StdioServerParameters(
        command=sys.executable,
        args=["-c", IN_FRONT, str(tmp_path / "platform.py"), hangs_at, *limits],
        env={"PYTHONPATH": str(ROOT / "packages")},
    )
    async with (
        asyncio.timeout(20),
        stdio_client(params) as streams,
        ClientSession(*streams) as session,
    ):
        await session.initialize()
        return [await session.call_tool("list_metrics", {}) for _ in range(2)]


@pytest.mark.parametrize(
    ("hangs_at", "start", "call", "says"),
    [
        ("initialize", "0.5", "30", "isn't available"),
        ("tools/list", "0.5", "30", "isn't available"),
        ("tools/call", "30", "0.5", "Try once more"),
    ],
)
def test_a_platform_server_that_hangs_is_an_error_not_a_wait(tmp_path, hangs_at, start, call, says):
    for answer in asyncio.run(_ask_twice(tmp_path, hangs_at, start, call)):
        assert answer.is_error
        [content] = answer.content
        error = json.loads(content.text)["error"]
        assert error["code"] == copilot.UNAVAILABLE
        assert says in error["message"]
        assert "within 0.5 seconds" in error["message"]
        assert "make connect" in error["message"]


CERTIFIED = {
    "sales": {
        "names": ["sales"],
        "definition": "By order date.",
        "tables": ["m.sales"],
        "dimensions": set(),
    },
    "visits": {
        "names": ["visits"],
        "definition": "By first visit.",
        "tables": ["m.visits"],
        "dimensions": {"experiment", "variant"},
    },
    "both": {
        "names": ["both"],
        "definition": None,
        "tables": ["m.sales", "m.visits"],
        "dimensions": set(),
    },
}


class _Lake:
    """A platform's server whose tables end on `days`, by metric; an exception is raised."""

    def __init__(self, **days):
        self.days = days
        self.calls = []
        self.limits = []

    async def call_tool(self, name, arguments, read_timeout_seconds):
        self.limits.append(read_timeout_seconds)
        if arguments.get("limit") != 1:
            self.calls.append(name)
            return copilot._result({"rows": [[5]]})
        [metric] = arguments["metrics"]
        self.calls.append(metric)
        day = self.days[metric]
        if isinstance(day, Exception):
            raise day
        if day == "error":
            return copilot._error("query_failed", "no")
        return copilot._result({"rows": [[day, 5]] if day else []})


def _numbers(monkeypatch, lake, metric="sales", tool="run_metric_query"):
    monkeypatch.setattr(copilot, "certified_metrics", lambda: CERTIFIED)
    arguments = {"metrics": [metric]} if tool == "run_metric_query" else {"experiment": "x"}
    answer = asyncio.run(copilot.forward(lake, tool, arguments))
    assert not answer.is_error
    payload = json.loads(answer.content[0].text)
    assert list(payload) == ["source", "data_up_to", "definitions", "warnings", "rows"]
    named = metric if tool == "run_metric_query" else "visits"
    definition = CERTIFIED[named]["definition"]
    assert payload["definitions"] == ({named: definition} if definition else {})
    assert payload["rows"] == [[5]]
    return payload["data_up_to"]


def test_numbers_say_how_recent_the_tables_behind_them_are(monkeypatch):
    lake = _Lake(sales="2026-12-28", visits="2026-11-04T00:00:00")
    assert _numbers(monkeypatch, lake) == {"m.sales": "2026-12-28"}
    assert lake.calls == ["sales", "run_metric_query"]  # the day first, then the numbers
    assert _numbers(monkeypatch, lake, tool="get_experiment_results") == {"m.visits": "2026-11-04"}
    both = {"m.sales": "2026-12-28", "m.visits": "2026-11-04"}
    assert _numbers(monkeypatch, lake, "both") == both

    lake.days["sales"] = "2026-12-29"  # loaded again while the server runs
    assert _numbers(monkeypatch, lake) == {"m.sales": "2026-12-29"}


@pytest.mark.parametrize(("metric", "tables"), [("sales", 1), ("both", 2)])
def test_the_date_and_the_numbers_together_stay_under_the_evals_limit(monkeypatch, metric, tables):
    lake = _Lake(sales="2026-12-28", visits="2026-11-04")
    _numbers(monkeypatch, lake, metric)
    assert lake.limits == [copilot.UP_TO_SECONDS / tables] * tables + [copilot.CALL_SECONDS]
    assert sum(lake.limits) * 1000 < int(claude.SETTINGS["MCP_TOOL_TIMEOUT"])


@pytest.mark.parametrize("day", [None, "error", MCPError(types.REQUEST_TIMEOUT, "slow")], ids=str)
def test_numbers_come_without_a_date_when_it_cannot_be_told(monkeypatch, day):
    lake = _Lake(sales=day, visits="2026-11-04")
    assert _numbers(monkeypatch, lake) == {"m.sales": None}
    assert _numbers(monkeypatch, lake, "both") == {"m.sales": None, "m.visits": "2026-11-04"}


RULES = {"up to": copilot.UP_TO, "warnings": copilot.WARNINGS, "means": copilot.MEANS}


def test_claude_is_told_how_to_look_for_a_reason():
    assert copilot.WHY in copilot.INSTRUCTIONS
    assert "moved_by" in copilot.CONTEXT_TOOL.description
    assert "moved_by" in copilot.COMPARE_TOOL.description


def test_claude_is_told_which_warnings_and_dates_need_care():
    assert copilot.LEAVE_OUT in copilot.INSTRUCTIONS
    assert copilot.EVENTS_UP_TO in copilot.INSTRUCTIONS
    assert all(copilot.LEAVE_OUT in copilot.NOTES[name] for name in copilot.NUMBERS)
    assert copilot.LEAVE_OUT in copilot.COMPARE_TOOL.description
    assert copilot.EVENTS_UP_TO in copilot.NOTES["get_experiment_results"]


@pytest.mark.parametrize("rule", RULES.values(), ids=RULES)
def test_claude_is_told_what_to_say_with_a_number(rule):
    assert rule in copilot.INSTRUCTIONS
    assert all(rule in copilot.NOTES[name] for name in copilot.NUMBERS)
    # A result of SQL has no metric's definition.
    assert (rule in copilot.SQL_TOOL.description) == (rule != copilot.MEANS)
    assert rule in copilot.COMPARE_TOOL.description


@pytest.mark.parametrize(
    ("arguments", "codes"),
    [
        ({}, ["data_is_old"]),
        ({"start": "2020-01-01"}, ["starts_before_data", "data_is_old"]),
        ({"start": "2020-01-02", "end": "2020-01-31"}, []),
        ({"end": "2020-02-01"}, ["ends_after_data", "data_is_old"]),
        ({"end": "2020-01-01"}, ["starts_before_data"]),
        ({"start": "2020-02-01"}, ["ends_after_data", "data_is_old"]),
    ],
)
def test_a_metric_query_gets_the_warnings_of_its_period(monkeypatch, arguments, codes):
    class Lake(_Lake):
        async def call_tool(self, name, arguments, read_timeout_seconds):
            self.days["sales"] = (
                "2020-01-02" if arguments.get("order_by") == ["metric_time__day"] else "2020-01-31"
            )
            return await super().call_tool(name, arguments, read_timeout_seconds)

    lake = Lake()
    monkeypatch.setattr(copilot, "certified_metrics", lambda: CERTIFIED)
    arguments = {"metrics": ["sales"]} | arguments
    platform = SimpleNamespace(
        stale_after={"m.sales": 2}, check_results=None, daily_rows=(), counting_changes=()
    )
    answer = asyncio.run(copilot.forward(lake, "run_metric_query", arguments, platform=platform))
    assert [w["code"] for w in json.loads(answer.content[0].text)["warnings"]] == codes
    assert sum(lake.limits) * 1000 < int(claude.SETTINGS["MCP_TOOL_TIMEOUT"])


def test_a_number_from_a_table_that_failed_a_check_is_held_back(monkeypatch):
    monkeypatch.setattr(copilot, "certified_metrics", lambda: CERTIFIED)
    platform = SimpleNamespace(
        stale_after={},
        check_results="checks.results",
        data_dir=None,
        daily_rows=(),
        counting_changes=(),
    )
    lake = _Lake(sales="2020-01-31", visits="2020-01-31")

    def ask(found, metric="sales"):
        monkeypatch.setattr(copilot, "connect", lambda data_dir: duckdb.connect())
        monkeypatch.setattr(copilot.verdicts, "read", lambda con, results, tables, *days: found)
        arguments = {"metrics": [metric]}
        return asyncio.run(copilot.forward(lake, "run_metric_query", arguments, platform=platform))

    day = dt.date(2020, 1, 10)
    answer = ask(({"m.sales": {"matches_raw": (day, day)}}, []))
    assert answer.is_error
    error = json.loads(answer.content[0].text)["error"]
    assert error["code"] == "check_failed"
    assert "m.sales: matches_raw" in error["message"]
    assert lake.calls == []  # no number was asked for

    answer = ask(({}, ["m.sales"]))
    assert not answer.is_error
    payload = json.loads(answer.content[0].text)
    assert [w["code"] for w in payload["warnings"]] == ["not_checked"]
    assert payload["rows"] == [[5]]


@pytest.mark.parametrize(
    "problem", [duckdb.IOException("locked"), copilot.sql_guard.SqlError("lake_missing", "gone")]
)
def test_no_number_when_the_check_results_cannot_be_read(monkeypatch, problem):
    def fail(data_dir):
        raise problem

    monkeypatch.setattr(copilot, "connect", fail)
    _no_number(monkeypatch)


def test_a_number_comes_all_the_same_when_missing_days_cannot_be_looked_for(monkeypatch):
    def fail(*_):
        raise duckdb.IOException("locked")

    lake = _Lake(sales="2026-12-28")
    monkeypatch.setattr(copilot, "certified_metrics", lambda: CERTIFIED)
    monkeypatch.setattr(copilot, "_gaps", fail)
    platform = SimpleNamespace(
        stale_after={}, check_results=None, daily_rows=(), counting_changes=()
    )
    arguments = {"metrics": ["sales"]}
    answer = asyncio.run(copilot.forward(lake, "run_metric_query", arguments, platform=platform))
    assert not answer.is_error
    codes = [w["code"] for w in json.loads(answer.content[0].text)["warnings"]]
    assert "days_not_checked" in codes


def test_no_number_when_reading_the_check_results_takes_too_long(monkeypatch):
    monkeypatch.setattr(copilot, "VERDICT_SECONDS", 0.05)
    monkeypatch.setattr(copilot, "_verdicts", lambda *_: time.sleep(0.3))
    _no_number(monkeypatch)


def _no_number(monkeypatch):
    monkeypatch.setattr(copilot, "certified_metrics", lambda: CERTIFIED)
    platform = SimpleNamespace(
        stale_after={},
        check_results="checks.results",
        data_dir=None,
        daily_rows=(),
        counting_changes=(),
    )
    lake = _Lake(sales="2020-01-31")
    asked = {"metrics": ["sales"]}
    answer = asyncio.run(copilot.forward(lake, "run_metric_query", asked, platform=platform))
    assert answer.is_error and lake.calls == []
    assert json.loads(answer.content[0].text)["error"]["code"] == "checks_unreadable"


def test_all_waiting_together_stays_under_the_evals_limit():
    waits = copilot.VERDICT_SECONDS + copilot.UP_TO_SECONDS + copilot.CALL_SECONDS
    assert waits * 1000 < int(claude.SETTINGS["MCP_TOOL_TIMEOUT"])


def test_get_context_without_a_graph_says_how_to_build_it(tmp_path, monkeypatch):
    monkeypatch.setattr("copilot.context.GRAPH", tmp_path / "context.duckdb")
    answer = copilot.context_result({"question": "What was NR?"})

    assert answer.is_error
    [content] = answer.content
    assert "make graph" in json.loads(content.text)["error"]["message"]


@pytest.mark.parametrize(
    ("args", "server"), [([], "copilot"), (["SERVER=platform"], "platform")], ids=["default", "set"]
)
def test_make_passes_the_server_on(args, server):
    # `echo` stands in for uv, so the recipe prints what it would run.
    env = {name: value for name, value in os.environ.items() if name != "SERVER"}
    for target, expected in (("eval", f"--server {server} "), ("ask", f" {server} single why\n")):
        command = ["make", "--no-print-directory", target, "UV=echo", "Q=why", *args]
        done = subprocess.run(
            command, cwd=ROOT, env=env, check=True, capture_output=True, text=True
        )
        assert expected in done.stdout
