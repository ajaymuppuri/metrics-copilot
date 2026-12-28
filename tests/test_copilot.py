"""The copilot's server without a platform, and the `SERVER=` choice. What it forwards is tested
on the connected lake, in the deployment's tests.
"""

import asyncio
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from copilot import server as copilot
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ROOT = Path(__file__).resolve().parents[1]


async def _ask(deployment, checkout):
    params = StdioServerParameters(
        command=sys.executable,
        args=[copilot.__file__, str(deployment)],
        env={"METRICS_PLATFORM_DIR": str(checkout)},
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

    assert names == [*copilot.TOOLS, "get_context"]
    assert "make connect" in instructions
    for answer in answers[:-1]:  # get_context needs only the graph
        assert answer.is_error
        [content] = answer.content
        error = json.loads(content.text)["error"]
        assert error["code"] == copilot.UNAVAILABLE
        assert "No metrics checkout" in error["message"]
        assert "Run `make install` and `make lake`" in error["message"]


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
platform = SimpleNamespace(python=sys.executable, server=sys.argv[1], env=dict)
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
    for target, expected in (("eval", f"--server {server} "), ("ask", f" {server} why\n")):
        command = ["make", "--no-print-directory", target, "UV=echo", "Q=why", *args]
        done = subprocess.run(
            command, cwd=ROOT, env=env, check=True, capture_output=True, text=True
        )
        assert expected in done.stdout
