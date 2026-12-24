"""Run one question as a user would in Claude, with an MCP server's tools, and record it.

`run_question` starts the server over stdio and runs the Messages API tool loop until Claude stops.
It grades nothing: it returns the Transcript that grading reads.

    python -m evals.agent <deployment folder> "<question>"    (`make ask Q="..."`)
"""

import asyncio
import datetime as dt
import json
import sys
import textwrap
import time
from collections import deque
from pathlib import Path

from anthropic import Anthropic, AsyncAnthropic
from anthropic.lib.tools.mcp import async_mcp_tool
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from evals.platform import Platform, PlatformError, find
from evals.transcript import ModelRequest, Outcome, ToolCall, Transcript, Usage

MODEL = "claude-sonnet-5-6"
EFFORT = "medium"
# A judgement, not measured: an answer should take 3 to 5 requests (find the metric, read about it,
# query it, answer), and this leaves room for retries. Check it against the first baseline run.
MAX_REQUESTS = 15
# Per reply, thinking included: a round number, far more than an answer needs. Above about 21,000
# the SDK insists on streaming.
MAX_TOKENS = 16_000
# For the server's start and for each of its calls. A server that hangs would stop the run for good.
MCP_TIMEOUT_SECONDS = 60.0
NO_CREDENTIALS = (
    "No Anthropic credentials. Run `ant auth login` or set ANTHROPIC_API_KEY (never commit a key)."
)


def has_credentials(client: Anthropic | AsyncAnthropic) -> bool:
    """Whether the SDK found any in the environment or an `ant auth login` profile."""
    return bool(client.api_key or client.auth_token or client.credentials)


def platform_server(platform: Platform) -> StdioServerParameters:
    """The data platform's own MCP server, on the connected lake."""
    # The server has no use for this process's Anthropic credentials.
    env = {k: v for k, v in platform.env().items() if not k.startswith("ANTHROPIC_")}
    script = platform.checkout / "packages" / "mcp_server" / "server.py"
    return StdioServerParameters(command=str(platform.python), args=[str(script)], env=env)


async def run_question(
    question: str,
    server: StdioServerParameters,
    *,
    model: str = MODEL,
    client: AsyncAnthropic | None = None,
    mcp_timeout: float = MCP_TIMEOUT_SECONDS,
) -> Transcript:
    """One question, one turn. A failure of the API or the server is an outcome, not an exception."""
    client = client or AsyncAnthropic()
    calls: list[ToolCall] = []
    requests: list[ModelRequest] = []
    reply = None
    failure: BaseException | None = None
    seconds = 0.0
    try:
        async with (
            stdio_client(server) as streams,
            ClientSession(*streams, read_timeout_seconds=mcp_timeout) as session,
        ):
            instructions = (await session.initialize()).instructions
            mcp = _Session(session)
            tools = [async_mcp_tool(t, mcp) for t in (await session.list_tools()).tools]
            # The server is already running in Claude, so its start and stop aren't timed.
            started = asked = time.monotonic()
            try:
                runner = client.beta.messages.tool_runner(
                    model=model,
                    max_tokens=MAX_TOKENS,
                    output_config={"effort": EFFORT},
                    # The app's prompt isn't ours (ADR-0006), so no other help is added.
                    system=f"Today is {dt.date.today().isoformat()}.\n\n{instructions or ''}".strip(),
                    messages=[{"role": "user", "content": question}],
                    tools=tools,
                    max_iterations=MAX_REQUESTS,
                    # Every request carries the whole conversation: nothing is kept on the server.
                    thread=False,
                )
                async for reply in runner:
                    requests.append(
                        ModelRequest(
                            text=_text(reply),
                            usage=_usage(reply.usage),
                            seconds=time.monotonic() - asked,
                        )
                    )
                    if reply.stop_reason != "tool_use":
                        continue  # the runner stops here, and runs no tool of this reply
                    # Runs the tools once: the runner sends this same response back to the model.
                    response = await runner.generate_tool_call_response()
                    calls += _calls(reply, response, len(requests) - 1, mcp.timings)
                    if mcp.failure:
                        failure = mcp.failure
                        break
                    asked = time.monotonic()
            finally:
                seconds = time.monotonic() - started
    except Exception as error:  # noqa: BLE001 - one failed run must not stop an eval run
        failure = error
    stop_reason = reply.stop_reason if reply else None
    return Transcript(
        question=question,
        model=model,
        outcome=_outcome(failure, stop_reason, len(requests)),
        error=_describe(failure) if failure else None,
        final_text=_text(reply) if reply else "",
        tool_calls=calls,
        stop_reason=stop_reason,
        requests=requests,
        seconds=seconds,
    )


class _Session:
    """The MCP session, remembering a failed call and how long each call took.

    The tool runner hands any exception to the model as a tool error. A tool's own error comes back
    as a result, so an exception here means the server or the connection failed.
    """

    def __init__(self, session: ClientSession):
        self.session = session
        self.failure: Exception | None = None
        self.timings: deque[tuple[str, float]] = deque()  # of the calls `_calls` hasn't read yet

    async def call_tool(self, name: str, arguments: dict):
        started = time.monotonic()
        try:
            return await self.session.call_tool(name, arguments)
        except Exception as error:
            self.failure = error
            raise
        finally:
            self.timings.append((name, time.monotonic() - started))


def _text(reply) -> str:
    return "".join(b.text for b in reply.content if b.type == "text")


def _calls(reply, response, request: int, timings: deque[tuple[str, float]]) -> list[ToolCall]:
    results = {r["tool_use_id"]: r for r in response["content"]}
    calls = []
    for block in reply.content:
        if block.type != "tool_use":
            continue
        result = results[block.id]
        content = result["content"]
        if not isinstance(content, str):
            content = "\n".join(c["text"] for c in content if c["type"] == "text")
        # The runner runs a reply's calls in order, and answers one for an unknown tool itself.
        timed = timings and timings[0][0] == block.name
        calls.append(
            ToolCall(
                name=block.name,
                input=block.input,
                result=content,
                is_error=result.get("is_error", False),
                request=request,
                seconds=timings.popleft()[1] if timed else 0.0,
            )
        )
    return calls


def _usage(usage) -> Usage:
    return Usage(
        input=usage.input_tokens,
        output=usage.output_tokens,
        cache_read=usage.cache_read_input_tokens or 0,
        cache_write=usage.cache_creation_input_tokens or 0,
    )


def _outcome(failure: BaseException | None, stop_reason: str | None, requests: int) -> Outcome:
    if failure:
        return Outcome.ERROR
    if stop_reason == "refusal":
        return Outcome.MODEL_REFUSAL
    # Claude wanted to go on, and the limit stopped it.
    if requests == MAX_REQUESTS and stop_reason in ("tool_use", "pause_turn"):
        return Outcome.MAX_TURNS
    return Outcome.COMPLETED


def _describe(error: BaseException) -> str:
    # The MCP client's task groups wrap what is raised inside them.
    while isinstance(error, BaseExceptionGroup):
        error = error.exceptions[0]
    return f"{type(error).__name__}: {error}"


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
    if transcript.error:
        lines.append(transcript.error)
    return "\n".join(lines)


def main(deployment: Path, question: str) -> None:
    if not question.strip():
        sys.exit('Ask a question: make ask Q="..."')
    client = AsyncAnthropic()
    if not has_credentials(client):
        sys.exit(NO_CREDENTIALS)
    try:
        server = platform_server(find(deployment))
    except PlatformError as error:
        sys.exit(str(error))
    transcript = asyncio.run(run_question(question, server, client=client))
    print(report(transcript))
    if transcript.outcome != Outcome.COMPLETED:
        sys.exit(1)


if __name__ == "__main__":
    main(Path(sys.argv[1]), sys.argv[2])
