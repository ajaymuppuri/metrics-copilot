"""Run Claude Code in print mode (`claude -p`), signed in with the user's plan (ADR-0023).

Every model call of the harness goes through `run`. Nothing of this machine's Claude Code setup
goes with it, and no API key or other provider setting reaches it. The flags and settings below
were checked against Claude Code 2.1.358.
"""

import asyncio
import json
import os
import re
import shutil
import subprocess
import tempfile
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ValidationError

COMMAND = "claude"
USES_PLAN = "Claude Code on your plan: this counts against its usage limits. No API key is used."
# For one call of `claude`, all its model requests and tool calls included. A judgement.
TIMEOUT_SECONDS = 600.0
LINE_LIMIT = 64 * 1024 * 1024  # bytes: a tool's result is one line
# What the user's shell may hold that would change who pays, which model answers or what it is
# told. Dropped by the start of the name, apart from the folder that keeps the sign-in.
DROPPED = ("ANTHROPIC_", "CLAUDE", "MCP_", "VERTEX_REGION_")
DROPPED_TOO = ("API_TIMEOUT_MS", "MAX_MCP_OUTPUT_TOKENS", "MAX_THINKING_TOKENS")
KEPT = ("CLAUDE_CONFIG_DIR",)
SETTINGS = {
    # A folder that can't exist: an `ant auth login` profile is an API organization's sign-in,
    # which Claude Code would use, or fall back to, and report like a plan's token.
    "ANTHROPIC_CONFIG_DIR": f"{os.devnull}/no-profiles",
    "ENABLE_TOOL_SEARCH": "false",  # the tools are given to the model, not searched for
    "ENABLE_CLAUDEAI_MCP_SERVERS": "false",  # the account's connectors
    "CLAUDE_CODE_DISABLE_CLAUDE_MDS": "1",
    "CLAUDE_CODE_DISABLE_ENVIRONMENT_INFO": "1",  # this machine's folder and system
    # A refused or unavailable model is not asked again, or swapped for another.
    "CLAUDE_CODE_DISABLE_REFUSAL_FALLBACK": "1",
    "CLAUDE_CODE_DISABLE_REFUSAL_RETRY": "1",
    "CLAUDE_CODE_DISABLE_MODEL_ACCESS_FALLBACK": "1",
    # A reply is always streamed: the tokens are in the stream's events.
    "CLAUDE_CODE_DISABLE_NONSTREAMING_FALLBACK": "1",
    "CLAUDE_CODE_MAX_OUTPUT_TOKENS": "16000",  # per reply, thinking included
    "DISABLE_AUTOUPDATER": "1",
    # For the server's start and for each of its calls.
    "MCP_TIMEOUT": "60000",
    "MCP_TOOL_TIMEOUT": "60000",
}
# The sign-in of `/login`, the only one taken: `oauth_token` can be an API organization's too.
PLAN_SIGN_IN = "claude.ai"
# Tools Claude Code may add by itself. Any other than these and the server's stops the call.
OWN_TOOLS = {"StructuredOutput", "EndConversation", "WaitForMcpServers"}
USAGE_LIMIT = re.compile(r"You've hit your .*limit|usage credits", re.IGNORECASE)
ON_CREDITS = "the plan's limit is used up, and going on would be billed to your usage credits"
NOT_INSTALLED = "Claude Code isn't installed: no `claude` on the PATH."
NOT_SIGNED_IN = (
    "Claude Code isn't signed in with a Claude plan. Run `claude`, then `/login` with your "
    "Claude account (an API key is never used)."
)


class ClaudeError(Exception):
    """The call of `claude` failed."""


class UsageLimit(ClaudeError):
    """The plan's usage limit is reached: further calls would fail too."""


@dataclass(frozen=True)
class Server:
    """An MCP server over stdio."""

    command: str
    args: list[str]
    env: dict[str, str] = field(default_factory=dict)  # on top of the one `claude` runs in
    name: str = "data"  # the model sees it, in the tools' names


@dataclass(frozen=True)
class Session:
    """A conversation that Claude Code keeps on disk, so that a later call can go on with it.

    Going on with one copies it to the new `id`, so `resume` itself stays as it was.
    """

    id: str  # a new UUID
    folder: Path  # empty, and the same for the whole conversation: Claude Code looks it up by that
    resume: str | None = None

    @property
    def options(self) -> list[str]:
        more = ["--resume", self.resume, "--fork-session"] if self.resume else []
        return ["--session-id", self.id, *more]


def environment() -> dict[str, str]:
    """This process's environment, as `claude` gets it."""
    kept = {
        name: value
        for name, value in os.environ.items()
        if name in KEPT or not (name.startswith(DROPPED) or name in DROPPED_TOO)
    }
    return kept | SETTINGS


def check_ready() -> str:
    """The account's email address, or "" when none is given.

    Raises unless `claude` is installed and signed in with a plan.
    """
    if shutil.which(COMMAND) is None:
        raise ClaudeError(NOT_INSTALLED)
    try:
        done = subprocess.run(
            [COMMAND, "--setting-sources", "", "auth", "status"],
            env=environment(),
            capture_output=True,
            text=True,
            timeout=60,
            check=False,  # it exits 1 when signed out
        )
        status = json.loads(done.stdout)
    except (subprocess.TimeoutExpired, ValueError) as error:
        raise ClaudeError(f"`claude auth status` gave no answer: {error}") from error
    if not status.get("loggedIn") or status.get("authMethod") != PLAN_SIGN_IN:
        raise ClaudeError(NOT_SIGNED_IN)
    return status.get("email") or ""


def describe(result: dict[str, Any]) -> str:
    """Why a result event says the call failed."""
    said = result.get("result") or "; ".join(result.get("errors") or [])
    return said or result.get("subtype", "no reason given")


def _check_start(event: dict[str, Any], server: Server | None) -> None:
    """Stop before the first request if the call isn't what was asked for."""
    if event.get("apiKeySource") != "none":
        raise ClaudeError(f"Claude Code would use an API key: {event.get('apiKeySource')}")
    servers = {s["name"]: s["status"] for s in event.get("mcp_servers", [])}
    wanted = {server.name: "connected"} if server else {}
    if servers != wanted:
        raise ClaudeError(f"MCP servers are {servers}, not {wanted}")
    prefix = f"mcp__{server.name}__" if server else None
    extra = [
        tool
        for tool in event.get("tools", [])
        if tool not in OWN_TOOLS and not (prefix and tool.startswith(prefix))
    ]
    if extra:
        raise ClaudeError(f"Claude Code gave the model tools of its own: {', '.join(extra)}")


def limits(server: Server | None) -> list[str]:
    """The options that leave Claude only the server's tools, and nothing of this machine's setup."""
    args = ["--tools", "", "--setting-sources", "", "--strict-mcp-config"]
    args += ["--disable-slash-commands", "--permission-mode", "dontAsk"]
    if server:
        config = {"type": "stdio", "command": server.command, "args": server.args}
        config |= {"env": server.env, "alwaysLoad": True}
        args += ["--mcp-config", json.dumps({"mcpServers": {server.name: config}})]
        args += ["--allowedTools", f"mcp__{server.name}"]
    return args


async def run(
    prompt: str,
    *,
    model: str,
    effort: str,
    system: str,
    server: Server | None = None,
    options: tuple[str, ...] = (),
    session: Session | None = None,
    on_event: Callable[[dict[str, Any]], None] | None = None,
    timeout: float = TIMEOUT_SECONDS,
) -> dict[str, Any]:
    """One call of `claude -p`, and its `result` event, which may say that it failed. Nothing of it
    is kept without a `session`. With one that goes on, the result counts all of its calls.

    `on_event` sees every event as it arrives, and may raise to stop the call.
    """
    args = ["-p", "--output-format", "stream-json", "--verbose", "--include-partial-messages"]
    args += ["--model", model, "--effort", effort, "--system-prompt", system]
    args += session.options if session else ["--no-session-persistence"]
    args += [*limits(server), *options]
    result = None
    rejected = False
    with tempfile.TemporaryDirectory() as temporary, tempfile.TemporaryFile() as errors:
        # Empty: no project files or settings to find.
        work = session.folder if session else Path(temporary) / "work"
        work.mkdir(parents=True, exist_ok=True)
        try:
            process = await asyncio.create_subprocess_exec(
                COMMAND,
                *args,
                cwd=work,
                env=environment(),
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=errors,
                limit=LINE_LIMIT,
            )
        except OSError as error:
            raise ClaudeError(f"claude didn't start: {error}") from error
        try:
            async with asyncio.timeout(timeout):
                try:
                    process.stdin.write(prompt.encode())
                    await process.stdin.drain()
                    process.stdin.close()
                except ConnectionError:
                    pass  # it stopped already: the missing result says so
                async for line in process.stdout:
                    try:
                        event = json.loads(line)
                    except ValueError:
                        continue  # a warning, not an event
                    if event.get("type") == "system" and event.get("subtype") == "init":
                        _check_start(event, server)
                    elif event.get("type") == "rate_limit_event":
                        limit = event["rate_limit_info"]
                        if limit.get("isUsingOverage"):  # the call would go on, and succeed
                            raise UsageLimit(ON_CREDITS)
                        rejected |= limit["status"] == "rejected"
                    elif event.get("type") == "result":
                        result = event
                    if on_event:
                        on_event(event)
                await process.wait()
        except TimeoutError as error:
            raise ClaudeError(f"claude was stopped after {timeout:g} seconds") from error
        finally:
            if process.returncode is None:
                process.kill()
                await process.wait()
        if result is None:
            errors.seek(0)
            said = errors.read().decode(errors="replace")[-2000:].strip()
            raise ClaudeError(f"claude ended without a result (exit {process.returncode}): {said}")
    if result.get("is_error") and (rejected or USAGE_LIMIT.search(describe(result))):
        raise UsageLimit(describe(result))
    return result


def structured[Schema: BaseModel](
    prompt: str, schema: type[Schema], *, system: str, model: str, effort: str
) -> tuple[Schema | None, str]:
    """A reply in the shape of `schema`, or why there is none, which a second try may mend.

    A call that fails raises ClaudeError.
    """
    wanted = json.dumps(schema.model_json_schema())
    result = asyncio.run(
        run(prompt, model=model, effort=effort, system=system, options=("--json-schema", wanted))
    )
    stop = result.get("stop_reason")
    if result.get("is_error"):
        retries = result.get("subtype") == "error_max_structured_output_retries"
        if not retries and stop != "refusal":
            raise ClaudeError(describe(result))
    elif (reply := result.get("structured_output")) is not None:
        try:
            return schema.model_validate(reply), ""
        except ValidationError as error:
            return None, str(error)
    return None, f"stop_reason {stop}, {result.get('subtype')}"
