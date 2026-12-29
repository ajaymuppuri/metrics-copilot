"""Run one question as a user would in Claude, with an MCP server's tools, and record it.

`run_question` has Claude Code answer it with the server's tools and no others (ADR-0023), and
reads what it did from the events. It grades nothing: it returns the Transcript that grading reads.

    python -m evals.agent <deployment folder> <server> "<question>"    (`make ask Q="..."`)
"""

import asyncio
import datetime as dt
import json
import os
import sys
import textwrap
import time
from dataclasses import replace
from pathlib import Path
from typing import Any

from copilot import query_log
from copilot import server as copilot
from copilot.profile import VARIABLE

from evals import claude
from evals.platform import ROOT, Platform, PlatformError, find
from evals.transcript import ModelRequest, Outcome, ToolCall, Transcript, Usage

MODEL = "claude-sonnet-5-6"
EFFORT = "medium"
# A judgement, not measured: an answer should take 3 to 5 requests (find the metric, read about it,
# query it, answer), and this leaves room for retries. Check it against the first baseline run.
MAX_REQUESTS = 15
# How Claude Code starts the text it gives the model in place of a result that is too long. The
# model has no tool to read the rest with.
CUT_OFF = ("<persisted-output>", "Error: result (")
# The MCP servers Claude can be given (`SERVER=`), the default first.
SERVERS = ("copilot", "platform")


def platform_server(platform: Platform) -> claude.Server:
    """The data platform's own MCP server, on the connected lake."""
    env = {k: v for k, v in platform.env().items() if os.environ.get(k) != v}
    return claude.Server(command=str(platform.python), args=[str(platform.server)], env=env)


def mcp_server(name: str, deployment: Path, platform: Platform) -> claude.Server:
    """The MCP server `name` of SERVERS. The model sees the same tool names with either."""
    if name == "platform":
        return platform_server(platform)
    # As no user and with SQL, so that the shell's COPILOT_USER or COPILOT_SQL can't change an
    # answer: Claude Code passes its environment on to the server.
    server = claude.Server(**copilot.command(deployment, platform, user=""))
    # Their queries go to a log of their own, unless the shell names one.
    log = os.environ.get(query_log.VARIABLE) or str(ROOT / "data" / "eval-queries.jsonl")
    return replace(server, env=server.env | {copilot.SQL_VARIABLE: "on", query_log.VARIABLE: log})


def as_user(server: claude.Server, user: str) -> claude.Server:
    """The copilot's `server`, asked as `user`. Each `claude -p` starts its own process of it."""
    return replace(server, env=server.env | {VARIABLE: user})


class _Recorder:
    """Builds the requests and tool calls from the events of one `claude -p`, timing each."""

    def __init__(self, server: claude.Server):
        self.prefix = f"mcp__{server.name}__"
        self.requests: list[dict[str, Any]] = []  # in the order they were made
        self.asked: dict[str, tuple[str, dict, int, float]] = {}  # by tool_use id
        # By tool_use id, in the order Claude asked: results of calls made together come in any.
        self.calls: dict[str, ToolCall | None] = {}
        self.started = None  # when the server was connected and the question went out
        self.mark = 0.0  # when the last request or tool result ended

    def __call__(self, event: dict[str, Any]) -> None:
        now = time.monotonic()
        kind = event.get("type")
        if kind == "system" and event.get("subtype") == "init":
            self.started = self.mark = now
        elif event.get("parent_tool_use_id"):
            return  # of a subagent, which there is none of
        elif kind == "stream_event":
            self._stream(event["event"], now)
        elif kind == "assistant" and event["message"].get("model") != "<synthetic>":
            # One block at a time. A synthetic message is Claude Code's own error text.
            for block in event["message"]["content"]:
                if block["type"] == "text":
                    self.requests[-1]["text"] += block["text"]
                elif block["type"] == "tool_use":
                    name = block["name"].removeprefix(self.prefix)
                    asked = (name, block["input"], len(self.requests) - 1, now)
                    self.asked[block["id"]] = asked
                    self.calls[block["id"]] = None
        elif kind == "user" and isinstance(event["message"]["content"], list):
            self._results(event, now)

    def _stream(self, event: dict[str, Any], now: float) -> None:
        """The API's own events, which hold the tokens: those of `assistant` are a first count."""
        if event["type"] == "message_start":
            usage = event["message"]["usage"]
            self.requests.append({"text": "", "usage": dict(usage), "stop": None, "seconds": 0.0})
        elif event["type"] == "message_delta":
            request = self.requests[-1]
            request["usage"] |= {k: v for k, v in event["usage"].items() if v is not None}
            request["stop"] = event["delta"].get("stop_reason")
        elif event["type"] == "message_stop":
            self.requests[-1]["seconds"] = now - self.mark
            self.mark = now

    def _results(self, event: dict[str, Any], now: float) -> None:
        meta = {m["id"]: m for m in event.get("tool_result_meta", [])}
        for block in event["message"]["content"]:
            if block["type"] != "tool_result" or block["tool_use_id"] not in self.asked:
                continue
            name, tool_input, request, since = self.asked.pop(block["tool_use_id"])
            content = block.get("content") or ""
            if not isinstance(content, str):
                content = "\n".join(c["text"] for c in content if c["type"] == "text")
            source = meta.get(block["tool_use_id"], {}).get("mcp_error_source")
            is_error = bool(block.get("is_error")) or content.startswith(CUT_OFF)
            # An error with no source never reached the server, as for an unknown tool.
            reached = source or not is_error
            self.calls[block["tool_use_id"]] = ToolCall(
                name=name,
                input=tool_input,
                result=content,
                is_error=is_error,
                request=request,
                seconds=now - since if reached else 0.0,
            )
            self.mark = now
            # A tool's own error goes back to the model. A server that is gone or hangs doesn't,
            # nor does the copilot's when the platform's server behind it, or its graph, is gone.
            gone = (copilot.UNAVAILABLE, copilot.NO_GRAPH)
            if source == "downstream_unreachable" or (is_error and any(c in content for c in gone)):
                raise claude.ClaudeError(f"the MCP server failed: {content}")


async def run_question(
    question: str,
    server: claude.Server,
    *,
    model: str = MODEL,
    timeout: float = claude.TIMEOUT_SECONDS,
) -> Transcript:
    """One question, one turn. A failure of the call or the server is an outcome, not an
    exception. A server that isn't connected stops the call before Claude is asked.
    """
    recorder = _Recorder(server)
    result: dict[str, Any] = {}
    error = None
    usage_limit = False
    try:
        result = await claude.run(
            question,
            model=model,
            effort=EFFORT,
            # Claude Code adds the server's instructions itself, and the app's prompt isn't ours
            # (ADR-0006), so no other help is added.
            system=f"Today is {dt.date.today().isoformat()}.",
            server=server,
            options=("--max-turns", str(MAX_REQUESTS)),
            on_event=recorder,
            timeout=timeout,
        )
    except Exception as failure:  # noqa: BLE001 - one failed run must not stop an eval run
        error = f"{type(failure).__name__}: {failure}"
        usage_limit = isinstance(failure, claude.UsageLimit)
    seconds = time.monotonic() - recorder.started if recorder.started else 0.0
    stops = [r["stop"] for r in recorder.requests]
    stops.append(result.get("stop_reason"))
    stop_reason = stops[-2] if len(stops) > 1 else None
    if error:
        outcome = Outcome.ERROR
    elif "refusal" in stops:
        outcome, stop_reason = Outcome.MODEL_REFUSAL, "refusal"
    elif "max_tokens" in stops:  # Claude Code goes on after it, but the answer was cut
        outcome, stop_reason = Outcome.COMPLETED, "max_tokens"
        if result.get("is_error"):  # the request after the cut may have failed for its own reason
            error = claude.describe(result)
    elif result["subtype"] == "error_max_turns":  # Claude wanted to go on
        outcome = Outcome.MAX_TURNS
    elif result.get("is_error") or result["subtype"] != "success":
        outcome, error = Outcome.ERROR, claude.describe(result)
    else:
        outcome = Outcome.COMPLETED
    return Transcript(
        question=question,
        model=model,
        outcome=outcome,
        error=error,
        usage_limit=usage_limit,
        final_text=recorder.requests[-1]["text"] if recorder.requests else "",
        tool_calls=[call for call in recorder.calls.values() if call],
        stop_reason=stop_reason,
        requests=[
            ModelRequest(text=r["text"], usage=_usage(r["usage"]), seconds=r["seconds"])
            for r in recorder.requests
        ],
        seconds=seconds,
        cost_usd=result.get("total_cost_usd"),
    )


def _usage(usage: dict[str, Any]) -> Usage:
    return Usage(
        input=usage.get("input_tokens") or 0,
        output=usage.get("output_tokens") or 0,
        cache_read=usage.get("cache_read_input_tokens") or 0,
        cache_write=usage.get("cache_creation_input_tokens") or 0,
    )


def report(transcript: Transcript) -> str:
    """The answer and the steps to it, for a person to read."""
    lines = [transcript.final_text or "(no answer)", "", "Steps:"]
    for number, request in enumerate(transcript.requests):
        usage = request.usage
        lines.append(
            f"{number + 1}. Claude, {request.seconds:.1f}s, "
            f"{usage.input} tokens in, {usage.output} out"
        )
        calls = [call for call in transcript.tool_calls if call.request == number]
        if calls and request.text:
            lines.append(textwrap.indent(request.text, "   "))
        for call in calls:
            lines.append(f"   {call.name} {json.dumps(call.input)}, {call.seconds:.1f}s")
            if call.is_error:
                lines.append(f"     error: {call.result}")
    stopped = f" ({transcript.stop_reason})" if transcript.stop_reason else ""
    lines.append("")
    lines.append(
        f"{transcript.outcome}{stopped}, {transcript.model}, "
        f"{len(transcript.requests)} requests, {transcript.seconds:.1f}s"
    )
    if transcript.cost_usd is not None:
        lines.append(f"API-equivalent cost ${transcript.cost_usd:.4f}, not what a plan is charged")
    if transcript.error:
        lines.append(transcript.error)
    return "\n".join(lines)


def main(deployment: Path, server_name: str, question: str) -> None:
    if not question.strip():
        sys.exit('Ask a question: make ask Q="..."')
    if server_name not in SERVERS:
        sys.exit(f"SERVER is {' or '.join(SERVERS)}, not {server_name!r}")
    try:
        claude.check_ready()
        server = mcp_server(server_name, deployment, find(deployment))
    except (claude.ClaudeError, PlatformError) as error:
        sys.exit(str(error))
    print(claude.USES_PLAN, file=sys.stderr)
    transcript = asyncio.run(run_question(question, server))
    print(report(transcript))
    if transcript.outcome != Outcome.COMPLETED:
        sys.exit(1)


if __name__ == "__main__":
    main(Path(sys.argv[1]), *sys.argv[2:])
