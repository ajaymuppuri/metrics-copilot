"""The agent runner and the real MCP server on the connected lake.

Claude Code is a stand-in (`tests/fake_claude.py`) that does its part with the server: it starts it
as `--mcp-config` says, calls a tool and prints the result as Claude Code does.
"""

import asyncio
import json
from pathlib import Path

import pytest
from evals.agent import platform_server, run_question
from evals.platform import find
from evals.transcript import Outcome

QUERY = {"metrics": ["net_revenue"], "group_by": ["metric_time__month"]}
QUERY |= {"order_by": ["metric_time__month"]}

BEHAVIOUR = f"""
import asyncio, json, os
from fake_claude import init, option, request, result, text, tool_result, use
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

QUERY = {QUERY!r}


async def ask(config):
    params = StdioServerParameters(
        command=config["command"], args=config["args"], env=dict(os.environ) | config["env"]
    )
    async with stdio_client(params) as streams, ClientSession(*streams) as session:
        await session.initialize()
        tools = [tool.name for tool in (await session.list_tools()).tools]
        found = await session.call_tool("run_metric_query", QUERY)
        return tools, found


def events(args, prompt):
    [config] = json.loads(option(args, "--mcp-config"))["mcpServers"].values()
    tools, found = asyncio.run(ask(config))
    content = json.dumps(found.structured_content, separators=(",", ":"))
    return [
        init(args, tools=tools),
        *request(use("run_metric_query", QUERY), stop="tool_use"),
        tool_result("toolu_1", content),
        *request(text("Tools: " + " ".join(sorted(tools)))),
        result(),
    ]
"""


@pytest.fixture(scope="module")
def platform():
    return find(Path(__file__).resolve().parents[1])


def test_the_server_on_the_lake_is_given_to_claude_and_its_rows_are_recorded(platform, fake_claude):
    fake_claude.behaviour(BEHAVIOUR)
    transcript = asyncio.run(
        run_question("What was net revenue by month?", platform_server(platform))
    )

    assert (transcript.outcome, transcript.error) == (Outcome.COMPLETED, None)
    assert transcript.final_text == (
        "Tools: compile_metric_query describe_metric get_experiment_results list_metrics "
        "run_metric_query"
    )
    expected = platform.run(
        "result = service.run(MetricQuery(metrics=('net_revenue',), "
        "group_by=('metric_time__month',), order_by=('metric_time__month',))).rows"
    )
    [call] = transcript.tool_calls
    assert (call.name, call.input, call.is_error) == ("run_metric_query", QUERY, False)
    assert expected
    assert json.loads(call.result)["rows"] == expected
    [sent] = fake_claude.calls
    args = sent["args"]
    config = json.loads(args[args.index("--mcp-config") + 1])["mcpServers"]["data"]
    # What the checkout's code needs, and nothing else of this process's environment.
    assert set(config["env"]) <= {
        "PYTHONPATH",
        "METRICS_DATA_DIR",
        "METRICS_DBT_TARGET",
        "DO_NOT_TRACK",
        "CLAUDE_CODE_OAUTH_TOKEN",
    }
    assert config["env"]["CLAUDE_CODE_OAUTH_TOKEN"] == ""
