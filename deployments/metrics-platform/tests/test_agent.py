"""The agent runner with a scripted Anthropic API and the real MCP server on the connected lake.

The client is the SDK's own, with its HTTP transport replaced, so no request leaves the process.
"""

import asyncio
import datetime as dt
import json
import sys
from pathlib import Path

import httpx2
import pytest
from anthropic import AsyncAnthropic
from evals.agent import MAX_REQUESTS, MODEL, platform_server, report, run_question
from evals.platform import find
from evals.transcript import Outcome, Usage
from mcp import StdioServerParameters

TOOLS = {
    "list_metrics",
    "describe_metric",
    "compile_metric_query",
    "run_metric_query",
    "get_experiment_results",
}
QUESTION = "What was net revenue by month?"
QUERY = {"metrics": ["net_revenue"], "group_by": ["metric_time__month"]}
QUERY |= {"order_by": ["metric_time__month"]}


@pytest.fixture(scope="module")
def platform():
    return find(Path(__file__).resolve().parents[1])


@pytest.fixture(scope="module")
def server(platform):
    return platform_server(platform)


class FakeApi:
    """Answers each model request with the next scripted reply; the last one repeats."""

    def __init__(self, *replies):
        self.replies = list(replies)
        self.requests = []

    def handle(self, request):
        self.requests.append(json.loads(request.content))
        reply = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        return reply if isinstance(reply, httpx2.Response) else httpx2.Response(200, json=reply)

    def client(self):
        return AsyncAnthropic(
            api_key="test",
            base_url="http://anthropic.invalid",
            max_retries=0,
            http_client=httpx2.AsyncClient(transport=httpx2.MockTransport(self.handle)),
        )


def message(stop_reason, *content, usage=None):
    return {
        "id": "msg_1",
        "type": "message",
        "role": "assistant",
        "model": MODEL,
        "content": list(content),
        "stop_reason": stop_reason,
        "stop_sequence": None,
        "usage": {"input_tokens": 1, "output_tokens": 1} | (usage or {}),
    }


def text(words):
    return {"type": "text", "text": words}


def use(name, tool_input, call_id="toolu_1"):
    return {"type": "tool_use", "id": call_id, "name": name, "input": tool_input}


def ask(api, server, **options):
    return asyncio.run(run_question(QUESTION, server, client=api.client(), **options))


def test_the_model_gets_the_five_tools_and_only_the_date_and_instructions(server):
    api = FakeApi(message("end_turn", text("Which month?")))
    transcript = ask(api, server)

    [request] = api.requests
    assert {tool["name"] for tool in request["tools"]} == TOOLS
    assert all(tool["description"] and tool["input_schema"] for tool in request["tools"])
    assert request["model"] == MODEL
    assert request["output_config"] == {"effort": "medium"}
    assert request["messages"] == [{"role": "user", "content": QUESTION}]
    today, _, instructions = request["system"].partition("\n\n")
    assert today == f"Today is {dt.date.today().isoformat()}."
    assert instructions.startswith("Answers questions about business metrics")

    assert transcript.outcome == Outcome.COMPLETED
    assert transcript.final_text == "Which month?"
    assert (transcript.question, transcript.model) == (QUESTION, MODEL)
    assert (transcript.stop_reason, transcript.error) == ("end_turn", None)
    assert transcript.tool_calls == []
    assert transcript.seconds > 0


def test_a_query_is_recorded_with_the_rows_the_service_gives(platform, server):
    api = FakeApi(
        message("tool_use", text("Looking."), use("run_metric_query", QUERY)),
        message("end_turn", text("Here it is.")),
    )
    transcript = ask(api, server)

    expected = platform.run(
        "result = service.run(MetricQuery(metrics=('net_revenue',), "
        "group_by=('metric_time__month',), order_by=('metric_time__month',))).rows"
    )
    [call] = transcript.tool_calls
    assert (call.name, call.input, call.is_error) == ("run_metric_query", QUERY, False)
    assert expected
    assert json.loads(call.result)["rows"] == expected
    # The record holds the text the model was given.
    [result] = api.requests[1]["messages"][-1]["content"]
    assert result["content"] == [{"type": "text", "text": call.result}]
    assert transcript.final_text == "Here it is."
    assert transcript.outcome == Outcome.COMPLETED
    printed = report(transcript)
    assert printed.startswith("Here it is.")
    assert f"run_metric_query {json.dumps(QUERY)}" in printed


def test_a_tool_error_goes_back_to_the_model_and_the_run_goes_on(server):
    api = FakeApi(
        message(
            "tool_use",
            use("run_metric_query", {"metrics": ["mrr"]}, "toolu_1"),
            use("run_metric_query", {"metrics": "not a list"}, "toolu_2"),
        ),
        message("end_turn", text("No certified metric covers that.")),
    )
    transcript = ask(api, server)

    unknown, invalid = transcript.tool_calls
    assert unknown.is_error and "mrr" in unknown.result
    assert invalid.is_error and invalid.result
    results = api.requests[1]["messages"][-1]["content"]
    assert [r["is_error"] for r in results] == [True, True]
    assert transcript.outcome == Outcome.COMPLETED
    assert transcript.final_text == "No certified metric covers that."


def test_tokens_are_counted_for_each_request_and_summed(server):
    cached = {"cache_read_input_tokens": 30, "cache_creation_input_tokens": 40}
    api = FakeApi(
        message(
            "tool_use",
            use("list_metrics", {}),
            usage={"input_tokens": 100, "output_tokens": 20} | cached,
        ),
        message("end_turn", text("Done."), usage={"input_tokens": 200, "output_tokens": 50}),
    )
    transcript = ask(api, server)

    assert [request.usage for request in transcript.requests] == [
        Usage(input=100, output=20, cache_read=30, cache_write=40),
        Usage(input=200, output=50),
    ]
    assert transcript.total_usage == Usage(input=300, output=70, cache_read=30, cache_write=40)


def test_each_step_is_recorded_with_its_text_and_time(server):
    api = FakeApi(
        message("tool_use", text("Which metrics are there?"), use("list_metrics", {})),
        message(
            "tool_use",
            text("Net revenue fits."),
            use("no_such_tool", {}, "toolu_1"),
            use("run_metric_query", QUERY, "toolu_2"),
        ),
        message("end_turn", text("Here it is.")),
    )
    transcript = ask(api, server)

    assert [request.text for request in transcript.requests] == [
        "Which metrics are there?",
        "Net revenue fits.",
        "Here it is.",
    ]
    calls = transcript.tool_calls
    assert [(call.name, call.request) for call in calls] == [
        ("list_metrics", 0),
        ("no_such_tool", 1),
        ("run_metric_query", 1),
    ]
    # The unknown tool never reached the server, and doesn't take the next call's time.
    assert [call.seconds > 0 for call in calls] == [True, False, True]
    assert all(request.seconds > 0 for request in transcript.requests)
    # The steps are parts of the whole, and none is counted twice.
    steps = sum(step.seconds for step in [*transcript.requests, *calls])
    assert steps <= transcript.seconds

    printed = report(transcript)
    order = ["Which metrics are there?", "list_metrics {}", "Net revenue fits.", "no_such_tool {}"]
    assert sorted(order, key=printed.index) == order


def test_the_run_stops_after_the_request_limit(server):
    api = FakeApi(message("tool_use", use("list_metrics", {})))
    transcript = ask(api, server)

    assert MAX_REQUESTS == 15
    assert len(api.requests) == len(transcript.requests) == len(transcript.tool_calls) == 15
    assert transcript.outcome == Outcome.MAX_TURNS


def test_an_answer_on_the_last_request_is_completed(server):
    replies = [message("tool_use", use("list_metrics", {}))] * (MAX_REQUESTS - 1)
    transcript = ask(FakeApi(*replies, message("end_turn", text("Done."))), server)

    assert len(transcript.requests) == MAX_REQUESTS
    assert transcript.outcome == Outcome.COMPLETED


def test_a_refusal_is_its_own_outcome_and_runs_no_tool(server):
    api = FakeApi(message("refusal", use("list_metrics", {})))
    transcript = ask(api, server)

    assert transcript.outcome == Outcome.MODEL_REFUSAL
    assert transcript.stop_reason == "refusal"
    assert (len(api.requests), transcript.tool_calls) == (1, [])


def test_an_api_failure_is_an_error_that_keeps_what_ran(server):
    failed = httpx2.Response(
        529, json={"type": "error", "error": {"type": "overloaded_error", "message": "busy"}}
    )
    api = FakeApi(message("tool_use", use("list_metrics", {})), failed)
    transcript = ask(api, server)

    assert transcript.outcome == Outcome.ERROR
    assert "busy" in transcript.error
    assert len(transcript.tool_calls) == len(transcript.requests) == 1


def test_a_server_that_does_not_start_is_an_error():
    api = FakeApi(message("end_turn", text("Done.")))
    transcript = ask(api, StdioServerParameters(command="/no/such/python"))

    assert transcript.outcome == Outcome.ERROR
    assert "FileNotFoundError" in transcript.error
    assert api.requests == []
    assert transcript.seconds == 0


def test_a_server_that_never_answers_its_start_is_an_error():
    api = FakeApi(message("end_turn", text("Done.")))
    silent = StdioServerParameters(
        command=sys.executable, args=["-c", "import sys; sys.stdin.read()"]
    )
    transcript = ask(api, silent, mcp_timeout=1)

    assert transcript.outcome == Outcome.ERROR
    assert "'initialize' timed out" in transcript.error
    assert api.requests == []


# A server that exits instead of answering its one tool.
DYING_SERVER = """
import os
from mcp.server.mcpserver import MCPServer

server = MCPServer(name="dying", log_level="CRITICAL")


@server.tool()
def die() -> str:
    os._exit(1)


server.run("stdio")
"""


def test_a_server_that_dies_during_a_call_is_an_error_not_a_tool_error():
    api = FakeApi(message("tool_use", use("die", {})), message("end_turn", text("Done.")))
    server = StdioServerParameters(command=sys.executable, args=["-c", DYING_SERVER])
    transcript = ask(api, server)

    assert transcript.outcome == Outcome.ERROR
    assert "Connection closed" in transcript.error
    assert [call.is_error for call in transcript.tool_calls] == [True]
    assert len(api.requests) == 1


# A server whose one tool never returns.
HANGING_SERVER = """
import asyncio
from mcp.server.mcpserver import MCPServer

server = MCPServer(name="hanging", log_level="CRITICAL")


@server.tool()
async def hang() -> str:
    await asyncio.Event().wait()


server.run("stdio")
"""


def test_a_call_that_never_returns_is_an_error():
    api = FakeApi(message("tool_use", use("hang", {})), message("end_turn", text("Done.")))
    server = StdioServerParameters(command=sys.executable, args=["-c", HANGING_SERVER])
    # Long enough for the server to start.
    transcript = ask(api, server, mcp_timeout=5)

    assert transcript.outcome == Outcome.ERROR
    assert "'tools/call' timed out" in transcript.error
    [call] = transcript.tool_calls
    assert call.is_error
    assert call.seconds >= 5
    assert len(api.requests) == 1
