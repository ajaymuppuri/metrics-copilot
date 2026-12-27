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
