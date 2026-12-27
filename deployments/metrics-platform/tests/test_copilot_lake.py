"""The copilot's server over real stdio, against the platform's own, on the connected lake."""

import asyncio
import json
import os
import signal
import subprocess
import threading
from pathlib import Path

import pytest
from copilot import server as copilot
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


def test_the_copilot_gives_what_the_platform_server_gives(platform):
    own = asyncio.run(_ask(mcp_server("platform", DEPLOYMENT, platform)))
    passed_on = asyncio.run(_ask(mcp_server("copilot", DEPLOYMENT, platform)))

    instructions, tools, results = passed_on
    *tools, added = tools
    assert (instructions, tools, results) == own
    assert added["name"] == "get_context"
    assert added["annotations"]["read_only_hint"] is True
    assert instructions
    assert [tool["name"] for tool in tools] == list(copilot.TOOLS)
    by_name = dict(zip((name for name, _ in CALLS), results, strict=True))
    assert "unknown_metric" in by_name["describe_metric"]["content"][0]["text"]
    assert by_name["run_metric_query"]["structured_content"]["rows"]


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
        call = {"name": "run_metric_query", "arguments": NET_REVENUE}
        answer = request(2, "tools/call", call)
        assert not answer.get("isError"), answer
        assert answer["structuredContent"]["rows"]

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
