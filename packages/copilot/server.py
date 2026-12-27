"""The copilot's MCP server (stdio): the data platform's tools, passed through, and `get_context`
(ADR-0006).

It starts the platform's own MCP server with that checkout's Python and forwards its instructions,
tools, results and errors as they are. Nothing of the platform is imported here. `get_context` is
answered here, from the knowledge graph, with or without the platform's server.

    python packages/copilot/server.py <deployment folder>    (`make mcp`)
    python packages/copilot/server.py <deployment folder> --config    (`make mcp-config`)

stdout carries the MCP protocol: logs go to stderr.
"""

import asyncio
import json
import sys
from contextlib import AsyncExitStack
from pathlib import Path

# Claude starts this file by its path, with next to no environment.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import duckdb
from evals.platform import ROOT, Platform, find
from mcp import ClientSession, MCPError, StdioServerParameters, types
from mcp.client.stdio import stdio_client
from mcp.server.lowlevel import Server
from mcp.server.stdio import stdio_server

from copilot.context import ContextError, get_context

NAME = "metrics-copilot"
# The error code of a call that never got an answer from the platform's server.
UNAVAILABLE = "platform_unavailable"
# Listed when the platform's server never started, so that a call can say why.
TOOLS = (
    "list_metrics",
    "describe_metric",
    "compile_metric_query",
    "run_metric_query",
    "get_experiment_results",
)
CONTEXT_TOOL = types.Tool(
    name="get_context",
    description=(
        "Call this first, with the user's question in their words. Returns the certified metrics, "
        "dimensions and business terms the question names, the tables and decision records behind "
        "them, and for a term with several meanings whether to ask which one is meant. It knows them "
        "by name and synonym only, so look in list_metrics for a metric it doesn't give. It runs no "
        "query."
    ),
    input_schema={
        "type": "object",
        "properties": {"question": {"type": "string"}},
        "required": ["question"],
    },
    annotations=types.ToolAnnotations(
        read_only_hint=True, destructive_hint=False, open_world_hint=False
    ),
)


def context_result(arguments: dict | None) -> types.CallToolResult:
    try:
        result, failed = get_context(str((arguments or {}).get("question", ""))), False
    except (ContextError, duckdb.Error) as error:
        message = f"{error}\nRun `make graph` in {ROOT}."
        result, failed = {"error": {"code": "graph_unavailable", "message": message}}, True
    text = types.TextContent(text=json.dumps(result, ensure_ascii=False))
    return types.CallToolResult(content=[text], is_error=failed)


def _unavailable(why: str) -> str:
    message = (
        f"The data platform's MCP server isn't running: {why}\n"
        f"Run `make connect` in {ROOT} to see what is wrong, then restart this server (in Claude "
        "Desktop, quit the app and open it again)."
    )
    return json.dumps({"error": {"code": UNAVAILABLE, "message": message}})


async def serve(deployment: Path) -> None:
    async with AsyncExitStack() as stack:
        session, why = None, ""
        try:
            platform = find(deployment)
            params = StdioServerParameters(
                command=str(platform.python), args=[str(platform.server)], env=platform.env()
            )
            streams = await stack.enter_async_context(stdio_client(params))
            # The results are passed on, not checked here.
            client = ClientSession(*streams, validate_tool_results=False)
            session = await stack.enter_async_context(client)
            instructions = (await session.initialize()).instructions
            tools = (await session.list_tools()).tools
        except Exception as error:  # noqa: BLE001 - whatever it is, the tools say it
            session, why = None, str(error)
            instructions = _unavailable(why)
            tools = [types.Tool(name=name, input_schema={"type": "object"}) for name in TOOLS]
            print(instructions, file=sys.stderr, flush=True)

        async def list_tools(_context, _params) -> types.ListToolsResult:
            return types.ListToolsResult(tools=[*tools, CONTEXT_TOOL])

        async def call_tool(_context, params) -> types.CallToolResult:
            if params.name == CONTEXT_TOOL.name:
                return context_result(params.arguments)
            reason = why
            if session:
                try:
                    return await session.call_tool(params.name, params.arguments)
                except MCPError as error:
                    if error.code != types.CONNECTION_CLOSED:
                        raise
                    reason = str(error)
            text = types.TextContent(text=_unavailable(reason))
            return types.CallToolResult(content=[text], is_error=True)

        server = Server(
            NAME, instructions=instructions, on_list_tools=list_tools, on_call_tool=call_tool
        )
        async with stdio_server() as (read, write):
            await server.run(read, write, server.create_initialization_options())


def command(deployment: Path, platform: Platform) -> dict:
    """How to start this server on `platform`, with absolute paths: an MCP config's entry."""
    return {
        "command": sys.executable,
        "args": [str(Path(__file__).resolve()), str(deployment.resolve())],
        "env": {"METRICS_PLATFORM_DIR": str(platform.checkout)},
    }


def main(argv: list[str]) -> None:
    deployment = Path(argv[0])
    if argv[1:] == ["--config"]:
        entry = command(deployment, find(deployment))
        print(json.dumps({"mcpServers": {NAME: entry}}, indent=2))
    else:
        asyncio.run(serve(deployment))


if __name__ == "__main__":
    main(sys.argv[1:])
