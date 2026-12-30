"""The copilot's server over real stdio, against the platform's own, on the connected lake."""

import asyncio
import json
import os
import signal
import subprocess
import threading
from dataclasses import replace
from pathlib import Path

import pytest
from copilot import server as copilot
from copilot.graph import build
from copilot.profile import VARIABLE, Profile, resolve_profile
from evals.agent import mcp_server
from evals.platform import find
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

pytestmark = pytest.mark.filterwarnings("ignore:.*not the pinned:UserWarning")
DEPLOYMENT = Path(__file__).resolve().parents[1]
NET_REVENUE = {"metrics": ["net_revenue"], "group_by": ["metric_time__month"]}
NET_REVENUE |= {"order_by": ["metric_time__month"]}
# A result, a tool's own errors, and a call of no tool.
CALLS = [
    ("list_metrics", {"search": "NR"}),
    ("describe_metric", {"name": "churn_rate"}),
    ("compile_metric_query", NET_REVENUE),
    ("run_metric_query", NET_REVENUE),
    ("get_experiment_results", {"experiment": "pricing_button_text"}),
    ("no_such_tool", {}),
]
# The last day that has a value of the metric, from all its days.
LAST_DAY = """
query = MetricQuery(metrics=(sys.argv[1],), group_by=("metric_time__day",))
result = max(day for day, value in service.run(query).rows if value is not None)[:10]
"""
# Starts the copilot's server on a graph of the test's own, not the checkout's data/.
ON_GRAPH = (
    "import sys; from pathlib import Path; sys.path.insert(0, sys.argv.pop(1));"
    "from copilot import context, server; context.GRAPH = Path(sys.argv.pop(1));"
    "server.main(sys.argv[1:])"
)


@pytest.fixture(scope="module")
def platform():
    return find(DEPLOYMENT)


async def _ask(server):
    """All that a client gets from `server`."""
    params = StdioServerParameters(
        command=server.command, args=server.args, env=dict(os.environ) | server.env
    )
    async with stdio_client(params) as streams, ClientSession(*streams) as session:
        instructions = (await session.initialize()).instructions
        tools = [tool.model_dump() for tool in (await session.list_tools()).tools]
        results = [(await session.call_tool(*call)).model_dump() for call in CALLS]
        return instructions, tools, results


@pytest.fixture(scope="module")
def graph(platform, tmp_path_factory):
    path = tmp_path_factory.mktemp("graph") / "context.duckdb"
    build(platform, path, DEPLOYMENT / "glossary.yaml")
    return path


def on_graph(server, graph):
    """`server`, the copilot's, on `graph`."""
    packages = Path(copilot.__file__).parents[1]
    return replace(server, args=["-c", ON_GRAPH, str(packages), str(graph), *server.args[1:]])


def test_the_copilot_adds_its_rules_and_the_source_to_the_platform_server(platform, graph):
    own = asyncio.run(_ask(mcp_server("platform", DEPLOYMENT, platform)))
    server = on_graph(mcp_server("copilot", DEPLOYMENT, platform), graph)
    passed_on = asyncio.run(_ask(server))

    own_instructions, own_tools, own_results = own
    instructions, (*tools, compare, sql, added), results = passed_on
    assert instructions == f"{copilot.INSTRUCTIONS}\n{copilot.UNCERTIFIED}\n" != own_instructions
    assert compare["name"] == "compare_periods"
    assert compare["annotations"]["read_only_hint"] is True
    assert sql["name"] == "run_sql"
    assert sql["annotations"]["read_only_hint"] is True
    assert added["name"] == "get_context"
    assert added["annotations"]["read_only_hint"] is True
    assert [tool["name"] for tool in tools] == list(copilot.TOOLS)
    for tool, before in zip(tools, own_tools, strict=True):
        assert tool["description"].startswith(before["description"])
        assert copilot.FIRST in tool["description"]
        assert tool | {"description": None} == before | {"description": None}

    sources, up_to, definitions = {}, {}, {}
    for (name, _), result, before in zip(CALLS, results, own_results, strict=True):
        if name in copilot.NUMBERS:
            payload = json.loads(result["content"][0]["text"])
            assert result["structured_content"] == payload
            sources[name] = payload.pop("source")
            up_to[name] = payload.pop("data_up_to")
            definitions |= payload.pop("definitions")
            assert isinstance(payload.pop("warnings"), list)
            assert payload == before["structured_content"]
        else:
            assert result == before
    assert sources["run_metric_query"] == {
        "certified": True,
        "metrics": ["net_revenue"],
        "tables": ["core_metrics.daily_revenue"],
    }
    assert sources["get_experiment_results"]["tables"] == ["core_metrics.experiment_visitors"]
    assert "experiment_conversion_rate" in sources["get_experiment_results"]["metrics"]
    assert set(definitions) == {"net_revenue", *sources["get_experiment_results"]["metrics"]}
    described = "result = {m['name']: m['description'] for m in service.list_metrics()}"
    described = platform.run(described)
    assert all(described[name].strip() == text.strip() for name, text in definitions.items())
    # Here the experiment ends long before the revenue.
    revenue, visitors = (platform.run(LAST_DAY, m) for m in ("net_revenue", "experiment_visitors"))
    assert up_to == {
        "run_metric_query": {"core_metrics.daily_revenue": revenue},
        "get_experiment_results": {"core_metrics.experiment_visitors": visitors},
    }
    by_name = dict(zip((name for name, _ in CALLS), results, strict=True))
    assert "unknown_metric" in by_name["describe_metric"]["content"][0]["text"]
    assert by_name["run_metric_query"]["structured_content"]["rows"]


@pytest.mark.parametrize("team", ["finance", "growth", "product", "sales"])
def test_each_dummy_user_has_their_team(graph, monkeypatch, team):
    monkeypatch.setattr("copilot.context.GRAPH", graph)
    monkeypatch.setenv(VARIABLE, f"{team}-user")
    assert resolve_profile(DEPLOYMENT) == Profile(f"{team}-user", team)


@pytest.mark.parametrize("user", ["", "nobody"])
def test_without_a_team_the_platform_tools_work_and_none_takes_one(platform, graph, user):
    server = on_graph(mcp_server("copilot", DEPLOYMENT, platform), graph)
    server = replace(server, env=server.env | {VARIABLE: user})
    _, tools, results = asyncio.run(_ask(server))

    for (name, _), result in zip(CALLS, results, strict=True):
        # CALLS also has a metric and a tool that don't exist.
        if name not in ("describe_metric", "no_such_tool"):
            assert not result["is_error"], result
    assert [tool["name"] for tool in tools] == [
        *copilot.TOOLS,
        "compare_periods",
        "run_sql",
        "get_context",
    ]
    for tool in tools:
        for parameter in tool["input_schema"].get("properties", {}):
            assert "user" not in parameter and "team" not in parameter


def test_get_context_answers_for_the_users_team(platform, graph):
    server = on_graph(mcp_server("copilot", DEPLOYMENT, platform), graph)
    server = replace(server, env=server.env | {VARIABLE: "sales-user"})

    async def ask():
        params = StdioServerParameters(
            command=server.command, args=server.args, env=dict(os.environ) | server.env
        )
        async with stdio_client(params) as streams, ClientSession(*streams) as session:
            await session.initialize()
            question = {"question": "What was our revenue?"}
            return await session.call_tool("get_context", question)

    [term] = json.loads(asyncio.run(ask()).content[0].text)["glossary"]
    assert term["use"] == "gross_billed_revenue"


class _NeverReached:
    async def call_tool(self, name, arguments):
        raise AssertionError(f"{name} reached the platform's server with {arguments}")


@pytest.mark.parametrize("tool", copilot.QUERIES)
@pytest.mark.parametrize("metrics", [["mrr"], ["net_revenue", "mrr"], '["mrr"]'])
def test_a_query_beyond_the_certified_metrics_is_refused_whole(graph, monkeypatch, tool, metrics):
    monkeypatch.setattr("copilot.context.GRAPH", graph)
    answer = asyncio.run(copilot.forward(_NeverReached(), tool, {"metrics": metrics}))

    assert answer.is_error
    error = json.loads(answer.content[0].text)["error"]
    if isinstance(metrics, str):
        assert error["code"] == "invalid_query"
    else:
        assert error["code"] == "unknown_metric"
        assert "Not certified: mrr." in error["message"]
        assert copilot.NOT_COVERED in error["message"]


def test_a_misspelt_name_gets_the_closest_certified_one(graph, monkeypatch):
    monkeypatch.setattr("copilot.context.GRAPH", graph)
    arguments = {"metrics": ["net_revenu"]}
    answer = asyncio.run(copilot.forward(_NeverReached(), "run_metric_query", arguments))

    assert json.loads(answer.content[0].text)["error"]["closest"][0] == "net_revenue"


@pytest.mark.parametrize("tool", sorted({*copilot.QUERIES, *copilot.NUMBERS}))
def test_without_a_graph_no_query_reaches_the_platform(tmp_path, monkeypatch, tool):
    monkeypatch.setattr("copilot.context.GRAPH", tmp_path / "context.duckdb")
    answer = asyncio.run(copilot.forward(_NeverReached(), tool, {"metrics": ["net_revenue"]}))

    assert answer.is_error
    error = json.loads(answer.content[0].text)["error"]
    assert error["code"] == copilot.NO_GRAPH
    assert "make graph" in error["message"]


def test_a_search_without_a_match_says_not_to_calculate(platform):
    async def search():
        server = mcp_server("copilot", DEPLOYMENT, platform)
        params = StdioServerParameters(
            command=server.command, args=server.args, env=dict(os.environ) | server.env
        )
        async with stdio_client(params) as streams, ClientSession(*streams) as session:
            await session.initialize()
            return await session.call_tool("list_metrics", {"search": "zzz"})

    answer = asyncio.run(search())

    assert answer.structured_content["metrics"] == []
    assert copilot.NOT_COVERED in answer.structured_content["message"]
    assert json.loads(answer.content[0].text) == answer.structured_content


def test_claude_desktop_can_start_it_and_is_told_when_the_platform_server_dies(platform):
    """With the entry of `make mcp-config` and next to no other environment, as Claude Desktop
    starts it. The protocol is spoken in raw lines.
    """
    entry = copilot.command(DEPLOYMENT, platform)
    process = subprocess.Popen(
        [entry["command"], *entry["args"]],
        env={"HOME": os.environ["HOME"], "PATH": "/usr/bin:/bin"} | entry["env"],
        cwd="/",
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    )
    give_up = threading.Timer(120, process.kill)
    give_up.start()

    def send(**message):
        process.stdin.write(json.dumps({"jsonrpc": "2.0"} | message) + "\n")
        process.stdin.flush()

    def request(number, method, params):
        send(id=number, method=method, params=params)
        # Every line of stdout must be the protocol's.
        reply = json.loads(process.stdout.readline())
        assert (reply["jsonrpc"], reply["id"]) == ("2.0", number)
        return reply["result"]

    try:
        client = {"name": "test", "version": "0"}
        hello = {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": client}
        assert request(1, "initialize", hello)["serverInfo"]["name"] == "metrics-copilot"
        send(method="notifications/initialized")
        call = {"name": "list_metrics", "arguments": {"search": "NR"}}  # needs no graph
        answer = request(2, "tools/call", call)
        assert not answer.get("isError"), answer
        assert answer["structuredContent"]["metrics"]

        children = subprocess.run(
            ["pgrep", "-P", str(process.pid)], check=True, capture_output=True, text=True
        )
        [child] = children.stdout.split()
        os.kill(int(child), signal.SIGKILL)

        for number in (3, 4):
            answer = request(number, "tools/call", call)
            assert answer["isError"]
            error = json.loads(answer["content"][0]["text"])["error"]
            assert error["code"] == copilot.UNAVAILABLE
            assert "make connect" in error["message"]
        process.stdin.close()
        assert process.stdout.read() == ""
        assert process.wait() == 0
    finally:
        give_up.cancel()
        process.kill()
