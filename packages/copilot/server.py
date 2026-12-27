"""The copilot's MCP server (stdio): the data platform's tools, passed through (ADR-0006).

It starts the platform's own MCP server with that checkout's Python and forwards its instructions,
tools, results and errors as they are. Nothing of the platform is imported here.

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

from evals.platform import ROOT, Platform, find
from mcp import ClientSession, MCPError, StdioServerParameters, types
from mcp.client.stdio import stdio_client
from mcp.server.lowlevel import Server
from mcp.server.stdio import stdio_server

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
            return types.ListToolsResult(tools=tools)

        async def call_tool(_context, params) -> types.CallToolResult:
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
