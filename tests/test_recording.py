"""What the agent runner records from Claude Code's events, with a stand-in for `claude`."""

import asyncio
import json

import pytest
from evals.agent import MAX_REQUESTS, MODEL, report, run_question
from evals.claude import Server
from evals.transcript import Outcome, Usage
from fake_claude import init, rate_limit, request, result, text, tool_result, use

QUESTION = "What was net revenue by month?"
SERVER = Server(command="python", args=["server.py"])


def ask(fake, *events, **options):
    fake.replies(events)
    return asyncio.run(run_question(QUESTION, SERVER, **options))


def test_the_question_goes_with_the_date_and_the_request_limit(fake_claude):
    transcript = ask(fake_claude, *request(text("Which month?")), result())

    [call] = fake_claude.calls
    args = call["args"]
    assert call["prompt"] == QUESTION
    # The server's instructions are Claude Code's to add: here they would be there twice.
    assert args[args.index("--system-prompt") + 1].startswith("Today is ")
    assert args[args.index("--system-prompt") + 1].count("\n") == 0
    assert args[args.index("--max-turns") + 1] == str(MAX_REQUESTS) == "15"
    assert transcript.outcome == Outcome.COMPLETED
    assert transcript.final_text == "Which month?"
    assert (transcript.question, transcript.model) == (QUESTION, MODEL)
    assert (transcript.stop_reason, transcript.error) == ("end_turn", None)
    assert transcript.tool_calls == []
    assert transcript.seconds > 0
    assert transcript.cost_usd == 0.003


def test_each_step_is_recorded_with_its_text_calls_tokens_and_time(fake_claude):
    cached = {"cache_read_input_tokens": 30, "cache_creation_input_tokens": 40}
    transcript = ask(
        fake_claude,
        *request(
            text("Which metrics are there?"),
            use("list_metrics", {}),
            stop="tool_use",
            usage={"input_tokens": 100, "output_tokens": 20} | cached,
        ),
        tool_result("toolu_1", '{"metrics":[]}'),
        *request(
            use("no_such_tool", {}, "toolu_2"),
            use("run_metric_query", {"metrics": ["mrr"]}, "toolu_3"),
            use("run_metric_query", {"metrics": ["net_revenue"]}, "toolu_4"),
            stop="tool_use",
        ),
        {"sleep": 0.05},
        # Calls made together can end in any order.
        tool_result("toolu_4", [{"type": "text", "text": '{"rows":[]}'}]),
        tool_result("toolu_3", "unknown_metric", "downstream_error"),
        tool_result("toolu_2", "No such tool", "no_such_tool"),
        *request(text("Here it is."), usage={"input_tokens": 200, "output_tokens": 50}),
        result(),
    )

    assert [r.text for r in transcript.requests] == ["Which metrics are there?", "", "Here it is."]
    assert [r.usage for r in transcript.requests] == [
        Usage(input=100, output=20, cache_read=30, cache_write=40),
        Usage(input=1, output=1),
        Usage(input=200, output=50),
    ]
    calls = transcript.tool_calls
    # The server's tools have their own names, in the order they were asked for.
    assert [(c.name, c.request, c.is_error) for c in calls] == [
        ("list_metrics", 0, False),
        ("no_such_tool", 1, True),
        ("run_metric_query", 1, True),
        ("run_metric_query", 1, False),
    ]
    assert calls[3].input == {"metrics": ["net_revenue"]}
    assert calls[3].result == '{"rows":[]}'
    # The unknown tool never reached the server.
    assert calls[1].seconds == 0 and calls[2].seconds >= 0.05 and calls[3].seconds >= 0.05
    assert all(r.seconds > 0 for r in transcript.requests)
    printed = report(transcript)
    assert printed.startswith("Here it is.")
    assert f"run_metric_query {json.dumps({'metrics': ['mrr']})}" in printed
    assert "API-equivalent cost $0.0030" in printed


@pytest.mark.parametrize(
    "cut",
    [
        "<persisted-output>\nOutput too large",
        "Error: result (90,000 characters) exceeds maximum allowed tokens.",
    ],
)
def test_a_result_the_model_did_not_get_is_an_error(fake_claude, cut):
    transcript = ask(
        fake_claude,
        *request(use("run_metric_query", {}), stop="tool_use"),
        tool_result("toolu_1", cut),
        *request(text("Too much.")),
        result(),
    )
    assert [c.is_error for c in transcript.tool_calls] == [True]


def test_the_request_limit_is_its_own_outcome(fake_claude):
    transcript = ask(
        fake_claude,
        *request(use("list_metrics", {}), stop="tool_use"),
        tool_result("toolu_1", "{}"),
        result("error_max_turns", stop_reason="tool_use"),
    )
    assert (transcript.outcome, transcript.stop_reason) == (Outcome.MAX_TURNS, "tool_use")
    assert transcript.error is None


def test_a_refusal_is_its_own_outcome(fake_claude):
    transcript = ask(
        fake_claude,
        *request(text("No."), stop="refusal"),
        result(is_error=True, stop_reason="refusal", result="API Error: flagged"),
    )
    assert (transcript.outcome, transcript.stop_reason) == (Outcome.MODEL_REFUSAL, "refusal")


def test_an_answer_cut_off_at_the_token_limit_stays_cut_off(fake_claude):
    transcript = ask(
        fake_claude,
        *request(text("Net revenue was"), stop="max_tokens"),
        *request(text("5 EUR.")),  # Claude Code goes on by itself
        result(),
    )
    assert (transcript.outcome, transcript.stop_reason) == (Outcome.COMPLETED, "max_tokens")


def test_a_request_that_fails_after_a_cut_answer_keeps_its_error(fake_claude):
    transcript = ask(
        fake_claude,
        *request(text("Net revenue was"), stop="max_tokens"),
        result(is_error=True, result="API Error: 529 Overloaded", stop_reason="stop_sequence"),
    )
    assert (transcript.outcome, transcript.stop_reason) == (Outcome.COMPLETED, "max_tokens")
    assert "529" in transcript.error


def test_a_failed_request_is_an_error_that_keeps_what_ran(fake_claude):
    transcript = ask(
        fake_claude,
        *request(use("list_metrics", {}), stop="tool_use"),
        tool_result("toolu_1", "{}"),
        result(is_error=True, result="API Error: 529 Overloaded", stop_reason="stop_sequence"),
    )
    assert transcript.outcome == Outcome.ERROR
    assert "529" in transcript.error and not transcript.usage_limit
    assert len(transcript.tool_calls) == len(transcript.requests) == 1


def test_a_usage_limit_is_an_error_that_can_be_told_apart(fake_claude):
    hit = "You've hit your weekly limit · resets Mon"
    transcript = ask(fake_claude, rate_limit(), result(is_error=True, result=hit))
    assert (transcript.outcome, transcript.usage_limit) == (Outcome.ERROR, True)
    assert transcript.error == f"UsageLimit: {hit}"


def test_a_server_that_is_not_connected_is_an_error_not_an_answer_without_tools(fake_claude):
    args = ["--mcp-config", json.dumps({"mcpServers": {"data": {}}})]
    transcript = ask(
        fake_claude, init(args, status="failed"), *request(text("I guess 5.")), result()
    )
    assert transcript.outcome == Outcome.ERROR
    assert "failed" in transcript.error
    assert (transcript.final_text, transcript.requests, transcript.seconds) == ("", [], 0)


def test_a_server_that_dies_or_hangs_is_an_error_not_a_tool_error(fake_claude):
    transcript = ask(
        fake_claude,
        *request(use("run_metric_query", {}), stop="tool_use"),
        tool_result("toolu_1", "Connection closed", "downstream_unreachable"),
        {"sleep": 60},
    )
    assert transcript.outcome == Outcome.ERROR
    assert "Connection closed" in transcript.error
    assert [c.is_error for c in transcript.tool_calls] == [True]


def test_a_call_that_never_ends_is_an_error(fake_claude):
    transcript = ask(fake_claude, *request(text("Looking.")), {"sleep": 60}, timeout=2)
    assert transcript.outcome == Outcome.ERROR
    assert "stopped after" in transcript.error
    assert transcript.final_text == "Looking."


@pytest.mark.parametrize("code", ["platform_unavailable", "graph_unavailable"])
def test_a_copilot_that_cannot_query_is_an_error_not_a_tool_error(fake_claude, code):
    said = f'{{"error": {{"code": "{code}", "message": "Connection closed"}}}}'
    transcript = ask(
        fake_claude,
        *request(use("list_metrics", {}), stop="tool_use"),
        tool_result("toolu_1", said, "downstream_error"),
        result(),
    )
    assert transcript.outcome == Outcome.ERROR
    assert code in transcript.error
