"""Run one question as a user would in Claude, with an MCP server's tools, and record it.

`run_question` has Claude Code answer it with the server's tools and no others (ADR-0023), and
reads what it did from the events. It grades nothing: it returns the Transcript that grading reads.

    python -m evals.agent <deployment folder> <server> <setup> "<question>"    (`make ask Q="..."`)
"""

import asyncio
import datetime as dt
import json
import math
import os
import sys
import tempfile
import textwrap
import time
from collections.abc import Callable, Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any

from agents import check
from copilot import query_log
from copilot import server as copilot
from copilot.profile import VARIABLE

from evals import claude, prices
from evals.platform import ROOT, Platform, PlatformError, find
from evals.transcript import Check, ModelRequest, Outcome, ToolCall, Transcript, Usage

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
# How Claude is set up to answer (`SETUP=`, ADR-0039), the default first.
SETUPS = ("single", "checked")
# How Claude Code starts the text that gives Claude the reason of a `Stop` hook.
SENT_BACK = "Stop hook feedback:"


def platform_server(platform: Platform) -> claude.Server:
    """The data platform's own MCP server, on the connected lake."""
    env = {k: v for k, v in platform.env().items() if os.environ.get(k) != v}
    return claude.Server(command=str(platform.python), args=[str(platform.server)], env=env)


def mcp_server(
    name: str, deployment: Path, platform: Platform, off: Sequence[str] = ()
) -> claude.Server:
    """The MCP server `name` of SERVERS. The model sees the same tool names with either. `off` are
    the pieces that the copilot's `get_context` leaves out.
    """
    if name == "platform":
        return platform_server(platform)
    # As no user and with SQL, so that the shell's COPILOT_ variables can't change an answer:
    # Claude Code passes its environment on to the server.
    server = claude.Server(**copilot.command(deployment, platform, user=""))
    # Their queries go to a log of their own, unless the shell names one.
    log = os.environ.get(query_log.VARIABLE) or str(ROOT / "data" / "eval-queries.jsonl")
    env = {copilot.SQL_VARIABLE: "on", query_log.VARIABLE: log}
    args = [*server.args, copilot.OFF_OPTION, ",".join(off)] if off else server.args
    return replace(server, args=args, env=server.env | env)


def as_user(server: claude.Server, user: str) -> claude.Server:
    """The copilot's `server`, asked as `user`. Each `claude -p` starts its own process of it."""
    return replace(server, env=server.env | {VARIABLE: user})


class _Recorder:
    """Builds the requests and tool calls from the events of one `claude -p`, timing each."""

    def __init__(self, server: claude.Server):
        self.prefix = f"mcp__{server.name}__"
        self.requests: list[dict[str, Any]] = []  # in the order they were made
        self.main: dict[str, Any] = {}  # the main conversation's last one, and its place
        self.main_at = -1
        self.by_id: dict[str, int] = {}  # the place of each agent's request, by message id
        self.asked: dict[str, tuple[str, dict, int, float]] = {}  # by tool_use id
        # By tool_use id, in the order Claude asked: results of calls made together come in any.
        self.calls: dict[str, ToolCall | None] = {}
        self.started = None  # when the server was connected and the question went out
        self.mark = 0.0  # when the last request or tool result ended
        self.drafted = 0  # how many requests there were when an answer was first sent back
        self.draft_seconds = 0.0
        self.draft_stop = "end_turn"
        self.answer_from = 0  # the first request after an answer was last sent back

    def __call__(self, event: dict[str, Any]) -> None:
        now = time.monotonic()
        kind = event.get("type")
        if kind == "system" and event.get("subtype") == "init":
            self.started = self.mark = now
        elif event.get("parent_tool_use_id"):
            if kind in ("assistant", "user"):  # others, such as `tool_progress`, hold no message
                self._agent(event, now)
        elif kind == "stream_event":
            self._stream(event["event"], now)
        elif kind == "assistant" and event["message"].get("model") != "<synthetic>":
            # One block at a time. A synthetic message is Claude Code's own error text.
            self._blocks(event, self.main_at, now)
        elif kind == "user" and isinstance(event["message"]["content"], list):
            self._results(event, now)
            said = "".join(b.get("text", "") for b in event["message"]["content"])
            if event.get("isSynthetic") and said.startswith(SENT_BACK):
                self.answer_from = len(self.requests)
                if not self.drafted:
                    self.drafted = len(self.requests)
                    self.draft_seconds = now - self.started
                    if any(r["stop"] == "max_tokens" for r in self.requests):
                        self.draft_stop = "max_tokens"

    def _agent(self, event: dict[str, Any], now: float) -> None:
        """An event of an agent. Its replies come without the API's events, so without their time,
        and with a first count of the output tokens, which is left out.
        """
        message = event["message"]
        if event["type"] == "assistant" and message.get("model") != "<synthetic>":
            if message["id"] not in self.by_id:  # one block at a time, too
                self.by_id[message["id"]] = len(self.requests)
                usage = message["usage"] | {"output_tokens": 0}
                self._request(usage, agent=event.get("subagent_type") or "unnamed")
            self._blocks(event, self.by_id[message["id"]], now)
        elif event["type"] == "user" and isinstance(message["content"], list):
            self._results(event, now)

    def _request(self, usage: dict[str, Any], agent: str = "") -> dict[str, Any]:
        new = {"text": "", "usage": dict(usage), "stop": None, "seconds": 0.0, "agent": agent}
        self.requests.append(new)
        return new

    def _blocks(self, event: dict[str, Any], request: int, now: float) -> None:
        for block in event["message"]["content"]:
            if block["type"] == "text":
                self.requests[request]["text"] += block["text"]
            elif block["type"] == "tool_use":
                name = block["name"].removeprefix(self.prefix)
                self.asked[block["id"]] = (name, block["input"], request, now)
                self.calls[block["id"]] = None

    def _stream(self, event: dict[str, Any], now: float) -> None:
        """The API's own events, which hold the tokens: those of `assistant` are a first count."""
        if event["type"] == "message_start":
            self.main_at = len(self.requests)
            self.main = self._request(event["message"]["usage"])
        elif event["type"] == "message_delta":
            request = self.main
            request["usage"] |= {k: v for k, v in event["usage"].items() if v is not None}
            request["stop"] = event["delta"].get("stop_reason")
        elif event["type"] == "message_stop":
            self.main["seconds"] = now - self.mark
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
                agent=(agent := self.requests[request]["agent"]),
            )
            if not agent:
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
    checked: bool = False,
    timeout: float = claude.TIMEOUT_SECONDS,
    session: claude.Session | None = None,
    spent: tuple[Usage, float] = (Usage(), 0.0),
    on_event: Callable[[dict[str, Any]], None] | None = None,
    note: str = "",
) -> Transcript:
    """One question, one turn. A failure of the call or the server is an outcome, not an
    exception. A server that isn't connected stops the call before Claude is asked.

    `checked` has the check in code read each answer, which can send it back (ADR-0039).
    `session` keeps the conversation or goes on with one. `spent` is then what Claude Code counted
    for it before, tokens and cost: the transcript has only this question's.
    `on_event` sees each event of Claude Code once it is recorded.
    `note` is what Claude has to know of the place that shows its answer. An eval has none. It goes
    with the question: a conversation keeps the system prompt it began with (tests/test_resume.py),
    so there it would miss a later one, and the day too.
    """
    if not checked:
        return await _ask(question, server, model, timeout, None, session, spent, on_event, note)
    with tempfile.TemporaryDirectory() as notes:
        folder = Path(notes)
        return await _ask(question, server, model, timeout, folder, session, spent, on_event, note)


def _check(notes: Path, recorder: _Recorder) -> Check:
    """What the check did, from what it wrote down."""
    lines = [json.loads(x) for f in notes.glob("*.jsonl") for x in f.read_text().splitlines()]
    verdicts = [line for line in lines if "verdict" in line]
    last = verdicts[-1] if verdicts else {"verdict": "none", "reason": "the check never ran"}
    results = [c for c in recorder.calls.values() if c and c.name in check.TOOLS and not c.is_error]
    if len(lines) - len(verdicts) < len(results):
        last = {"verdict": check.FAILED, "reason": "it didn't see every result"}
    return Check(
        sent_back=sum(v["verdict"] == check.SENT_BACK for v in verdicts),
        failed="" if last["verdict"] == check.OK else f"{last['verdict']}: {last['reason']}",
        drafted=recorder.drafted,
        draft_seconds=recorder.draft_seconds,
        draft_stop=recorder.draft_stop,
    )


async def _ask(
    question: str,
    server: claude.Server,
    model: str,
    timeout: float,
    notes: Path | None,
    session: claude.Session | None,
    spent: tuple[Usage, float],
    on_event: Callable[[dict[str, Any]], None] | None,
    note: str,
) -> Transcript:
    options = ["--max-turns", str(MAX_REQUESTS)]
    if notes:
        options += ["--settings", json.dumps(check.settings(notes, server.name))]
    recorder = _Recorder(server)

    def seen(event: dict[str, Any]) -> None:
        recorder(event)
        if on_event:
            on_event(event)

    today = f"Today is {dt.date.today().isoformat()}."
    result: dict[str, Any] = {}
    error = None
    usage_limit = False
    try:
        result = await claude.run(
            f"<page>\n{today} {note}\n</page>\n\n{question}" if note else question,
            model=model,
            effort=EFFORT,
            # Claude Code adds the server's instructions itself, and the app's prompt isn't ours
            # (ADR-0006), so no other help is added.
            system=today,
            server=server,
            options=tuple(options),
            session=session,
            on_event=seen,
            timeout=timeout,
        )
    except Exception as failure:  # noqa: BLE001 - one failed run must not stop an eval run
        error = f"{type(failure).__name__}: {failure}"
        usage_limit = isinstance(failure, claude.UsageLimit)
    seconds = time.monotonic() - recorder.started if recorder.started else 0.0
    main = [r for r in recorder.requests if not r["agent"]]
    # An answer that was sent back and cut off says nothing about the one that replaced it.
    stops = [r["stop"] for r in recorder.requests[recorder.answer_from :] if not r["agent"]]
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
    whole = _whole(result)
    # A part of the call has a cost only if the prices also explain Claude Code's for all of it.
    expected = prices.cost(whole, model) if whole and set(result["modelUsage"]) == {model} else None
    cost = total = result.get("total_cost_usd")
    priced = None not in (expected, total) and math.isclose(expected, total, abs_tol=1e-7)
    if session and session.resume:
        whole = whole - spent[0] if whole else None
        cost = None if total is None else total - spent[1]
    return Transcript(
        question=question,
        model=model,
        outcome=outcome,
        error=error,
        usage_limit=usage_limit,
        final_text=main[-1]["text"] if main else "",
        tool_calls=[call for call in recorder.calls.values() if call],
        stop_reason=stop_reason,
        requests=[
            ModelRequest(
                text=r["text"],
                usage=(usage := _usage(r["usage"])),
                seconds=r["seconds"],
                agent=r["agent"],
                cost_usd=prices.cost(usage, model) if priced and not r["agent"] else None,
            )
            for r in recorder.requests
        ],
        whole=whole,
        # A call that failed may have ended before there was an answer to check.
        check=_check(notes, recorder) if notes and outcome != Outcome.ERROR else None,
        seconds=seconds,
        cost_usd=cost,
    )


def _usage(usage: dict[str, Any]) -> Usage:
    return Usage(
        input=usage.get("input_tokens") or 0,
        output=usage.get("output_tokens") or 0,
        cache_read=usage.get("cache_read_input_tokens") or 0,
        cache_write=usage.get("cache_creation_input_tokens") or 0,
        cache_write_1h=(usage.get("cache_creation") or {}).get("ephemeral_1h_input_tokens") or 0,
    )


def _whole(result: dict[str, Any]) -> Usage | None:
    """The tokens of all models and agents together. The result's own `usage` leaves agents out."""
    used = (result.get("modelUsage") or {}).values()
    found = (
        Usage(
            input=u["inputTokens"],
            output=u["outputTokens"],
            cache_read=u["cacheReadInputTokens"],
            cache_write=u["cacheCreationInputTokens"],
            cache_write_1h=u.get("cacheCreationEphemeral1hInputTokens") or 0,
        )
        for u in used
    )
    return sum(found, Usage()) if used else None


def report(transcript: Transcript) -> str:
    """The answer and the steps to it, for a person to read."""
    lines = [transcript.final_text or "(no answer)", "", "Steps:"]
    for number, request in enumerate(transcript.requests):
        usage = request.usage
        if request.agent:
            lines.append(f"{number + 1}. {request.agent}, {usage.input} tokens in")
        else:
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
    if transcript.check:
        lines.append(f"The check sent the answer back {transcript.check.sent_back} time(s)")
        if transcript.check.failed:
            lines.append(f"The answer did NOT pass the check: {transcript.check.failed}")
    if transcript.error:
        lines.append(transcript.error)
    return "\n".join(lines)


def bad_setup(setup: str, server: str) -> str:
    """Why this setup can't be used with this server, if it can't."""
    if setup not in SETUPS:
        return f"SETUP is {' or '.join(SETUPS)}, not {setup!r}"
    if setup == "checked" and server != "copilot":
        return "SETUP=checked reads the source in the copilot's results: it needs SERVER=copilot"
    return ""


def main(deployment: Path, server_name: str, setup: str, question: str) -> None:
    if not question.strip():
        sys.exit('Ask a question: make ask Q="..."')
    if server_name not in SERVERS:
        sys.exit(f"SERVER is {' or '.join(SERVERS)}, not {server_name!r}")
    if wrong := bad_setup(setup, server_name):
        sys.exit(wrong)
    try:
        claude.check_ready()
        server = mcp_server(server_name, deployment, find(deployment))
    except (claude.ClaudeError, PlatformError) as error:
        sys.exit(str(error))
    print(claude.USES_PLAN, file=sys.stderr)
    transcript = asyncio.run(run_question(question, server, checked=setup == "checked"))
    print(report(transcript))
    if transcript.outcome != Outcome.COMPLETED:
        sys.exit(1)


if __name__ == "__main__":
    main(Path(sys.argv[1]), *sys.argv[2:])
