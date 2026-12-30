"""What the agent runner records from Claude Code's events, with a stand-in for `claude`."""

import asyncio
import json

import pytest
from agents import check
from evals.agent import MAX_REQUESTS, MODEL, bad_setup, report, run_question
from evals.claude import Server
from evals.transcript import Outcome, Part, Usage
from fake_claude import (
    agent_request,
    feedback,
    init,
    model_usage,
    rate_limit,
    request,
    result,
    text,
    tool_result,
    use,
)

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
    assert calls[1].seconds == 0 and calls[2].seconds >= 0.04 and calls[3].seconds >= 0.04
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


def start(agent, call_id):
    call = {"type": "tool_use", "id": call_id, "name": "Agent", "input": {"subagent_type": agent}}
    return request(call, stop="tool_use", usage={"input_tokens": 1000, "output_tokens": 100})


def of_agent(event, call_id):
    return event | {"parent_tool_use_id": call_id}


CACHE = {"cache_creation_input_tokens": 300, "cache_creation": {"ephemeral_1h_input_tokens": 200}}


def two_agents(**done):
    """A lead with two agents, in the shapes and the order Claude Code 2.1.358 gave them."""
    lead = start("filters", "toolu_a")
    return [
        *lead[:-1],
        # Agents begin before the lead's own request has ended.
        *agent_request("m1", text("Net revenue."), agent="filters", call_id="toolu_a"),
        lead[-1],
        tool_result("toolu_a", "net_revenue"),
        *start("lookup", "toolu_b"),
        *agent_request(
            "m2",
            text("Looking."),
            use("run_metric_query", {}, "toolu_c"),
            agent="lookup",
            call_id="toolu_b",
            usage={"input_tokens": 50, "cache_read_input_tokens": 2000} | CACHE,
        ),
        of_agent(tool_result("toolu_c", '{"rows":[[5]]}'), "toolu_b"),
        *agent_request("m3", text("It is 5."), agent="lookup", call_id="toolu_b"),
        tool_result("toolu_b", "It is 5."),
        *request(text("5 EUR."), usage={"input_tokens": 1000, "output_tokens": 100}),
        result(**done),
    ]


# 3 lead requests of 1000 in and 100 out, and 1 + 50 + 1 in and 700 out of the agents.
WHOLE = model_usage(3052, 1000, 2000, 300, 200)
# (3052 * 2 + 1000 * 10 + 2000 * 0.1 + 100 * 2.5 + 200 * 4) / 1,000,000
COST = 0.017354


def test_each_request_and_call_says_which_agent_made_it(fake_claude):
    transcript = ask(fake_claude, *two_agents(modelUsage=WHOLE, total_cost_usd=COST))

    assert transcript.final_text == "5 EUR."
    assert (transcript.outcome, transcript.stop_reason) == (Outcome.COMPLETED, "end_turn")
    assert [(r.agent, r.text) for r in transcript.requests] == [
        ("", ""),
        ("filters", "Net revenue."),
        ("", ""),
        ("lookup", "Looking."),
        ("lookup", "It is 5."),
        ("", "5 EUR."),
    ]
    assert [(c.name, c.agent, c.request) for c in transcript.tool_calls] == [
        ("Agent", "", 0),
        ("Agent", "", 2),
        ("run_metric_query", "lookup", 3),
    ]
    assert transcript.tool_calls[2].result == '{"rows":[[5]]}'
    assert "4. lookup, 50 tokens in" in report(transcript)


def test_the_tokens_and_cost_of_a_question_hold_its_agents(fake_claude):
    transcript = ask(fake_claude, *two_agents(modelUsage=WHOLE, total_cost_usd=COST))

    whole = Usage(input=3052, output=1000, cache_read=2000, cache_write=300, cache_write_1h=200)
    assert transcript.total_usage == whole and not transcript.tokens_differ
    lead, together, filters, lookup = transcript.parts
    # 3000 * 2 + 300 * 10 = 9000, and the rest of 17354
    assert (lead.name, lead.requests, lead.tokens) == ("lead", 3, Usage(input=3000, output=300))
    assert lead.cost_usd == pytest.approx(0.009)
    assert (together.name, together.requests) == ("all agents", 3)
    assert together.tokens == whole - lead.tokens
    assert together.cost_usd == pytest.approx(0.008354)
    # Claude Code doesn't say how many output tokens each one had.
    assert filters == Part(name="filters", requests=1, tokens=Usage(input=1))
    assert (lookup.name, lookup.requests, lookup.cost_usd) == ("lookup", 2, None)
    assert (lookup.tokens.input, lookup.tokens.output, lookup.tokens.cache_write_1h) == (51, 0, 200)


@pytest.mark.parametrize("off", [0.0001, -0.0001])
def test_a_part_has_no_cost_when_the_prices_do_not_explain_the_whole(fake_claude, off):
    transcript = ask(fake_claude, *two_agents(modelUsage=WHOLE, total_cost_usd=COST + off))
    assert [part.cost_usd for part in transcript.parts] == [None] * 4
    assert transcript.cost_usd == COST + off
    assert not transcript.tokens_differ


def test_a_part_has_no_cost_when_another_model_was_used_too(fake_claude):
    both = WHOLE | {"another-model": model_usage()["claude-sonnet-5-6"]}
    transcript = ask(fake_claude, *two_agents(modelUsage=both, total_cost_usd=COST))
    assert [part.cost_usd for part in transcript.parts] == [None] * 4


@pytest.mark.parametrize("input", [3051, 3053])
def test_a_request_that_was_not_seen_is_noticed(fake_claude, input):
    used = model_usage(input, 1000, 2000, 300, 200)
    cost = COST + (input - 3052) * 2 / 1_000_000  # so the prices do explain the whole
    transcript = ask(fake_claude, *two_agents(modelUsage=used, total_cost_usd=cost))
    assert transcript.tokens_differ
    assert transcript.total_usage.input == input  # Claude Code's count is the one used
    assert [part.name for part in transcript.parts] == ["lead", "filters", "lookup"]
    assert [part.cost_usd for part in transcript.parts] == [None] * 3


def test_an_agents_event_without_a_message_changes_nothing(fake_claude):
    events = two_agents(modelUsage=WHOLE, total_cost_usd=COST)
    waits = {"type": "tool_progress", "tool_use_id": "toolu_c", "parent_tool_use_id": "toolu_b"}
    transcript = ask(fake_claude, *events[:-3], waits, *events[-3:])
    assert (transcript.outcome, transcript.final_text) == (Outcome.COMPLETED, "5 EUR.")
    assert not transcript.tokens_differ


@pytest.mark.parametrize(("output", "differ"), [(9, True), (10, False), (11, True)])
def test_without_agents_the_output_has_to_agree_too(fake_claude, output, differ):
    answer = request(text("5."), usage={"input_tokens": 7, "output_tokens": 10})
    transcript = ask(fake_claude, *answer, result(modelUsage=model_usage(7, output)))
    assert transcript.tokens_differ == differ
    assert transcript.parts == []


def test_two_requests_that_look_the_same_keep_their_own_calls(fake_claude):
    transcript = ask(
        fake_claude,
        *request(use("list_metrics", {}, "toolu_1"), stop="tool_use"),
        tool_result("toolu_1", "{}"),
        *request(use("list_metrics", {}, "toolu_2"), stop="tool_use"),
        tool_result("toolu_2", "{}"),
        *request(text("None.")),
        result(),
    )
    assert [call.request for call in transcript.tool_calls] == [0, 1]


def checked(fake, monkeypatch, verdicts, *events, results=0):
    """Ask with the check, whose hook isn't run by the stand-in: `verdicts` are what it noted,
    after the sources of so many `results`.
    """
    made = check.settings

    def noted(folder, server):
        lines = [json.dumps({"source": {}})] * results
        lines += [json.dumps({"verdict": v, "reason": "no label"}) for v in verdicts]
        (folder / "s.p.jsonl").write_text("".join(f"{line}\n" for line in lines))
        return made(folder, server)

    monkeypatch.setattr(check, "settings", noted)
    return ask(fake, *events, checked=True)


SENT_BACK_ONCE = [
    *request(use("run_sql", {}), stop="tool_use", usage={"input_tokens": 1000}),
    tool_result("toolu_1", "{}"),
    *request(text("It is 5."), usage={"input_tokens": 1000, "output_tokens": 100}),
    feedback("no label"),
    *request(text("It is 5, uncertified."), usage={"input_tokens": 1000, "output_tokens": 100}),
]


def test_the_first_draft_is_kept_beside_the_answer(fake_claude, monkeypatch):
    # 3000 * 2 + 201 * 10
    done = result(modelUsage=model_usage(3000, 201), total_cost_usd=0.00801)
    transcript = checked(
        fake_claude, monkeypatch, ["sent back", "ok"], *SENT_BACK_ONCE, done, results=1
    )

    assert transcript.final_text == "It is 5, uncertified."
    assert (transcript.check.sent_back, transcript.check.failed) == (1, "")
    draft = transcript.draft()
    assert (draft.final_text, draft.outcome, draft.check) == ("It is 5.", Outcome.COMPLETED, None)
    assert (len(draft.requests), len(draft.tool_calls)) == (2, 1)
    assert draft.total_usage == Usage(input=2000, output=101)
    assert draft.cost_usd == pytest.approx(0.00501)
    assert 0 < draft.seconds <= transcript.seconds
    assert "sent the answer back 1 time(s)" in report(transcript)


def test_a_draft_has_no_cost_when_the_prices_do_not_explain_the_whole(fake_claude, monkeypatch):
    done = result(modelUsage=model_usage(3000, 201), total_cost_usd=9.0)
    transcript = checked(
        fake_claude, monkeypatch, ["sent back", "ok"], *SENT_BACK_ONCE, done, results=1
    )
    assert (transcript.cost_usd, transcript.draft().cost_usd) == (9.0, None)


def test_an_answer_that_was_not_sent_back_is_its_own_draft(fake_claude, monkeypatch):
    transcript = checked(fake_claude, monkeypatch, ["ok"], *request(text("5.")), result())
    assert (transcript.check.sent_back, transcript.check.failed) == (0, "")
    assert transcript.draft() is None


@pytest.mark.parametrize(
    ("verdicts", "why"),
    [
        ([], "none: the check never ran"),
        (["waiting"], "waiting: no label"),
        (["sent back"], "sent back: no label"),
        (["sent back", "gave up"], "gave up: no label"),
        (["failed"], "failed: no label"),
    ],
)
def test_an_answer_that_did_not_pass_the_check_is_told(fake_claude, monkeypatch, verdicts, why):
    transcript = checked(fake_claude, monkeypatch, verdicts, *request(text("5.")), result())
    assert transcript.check.failed == why
    assert "did NOT pass the check" in report(transcript)


def test_only_the_checked_setup_has_the_hooks(fake_claude, monkeypatch):
    checked(fake_claude, monkeypatch, ["ok"], *request(text("5.")), result())
    assert ask(fake_claude, *request(text("5.")), result()).check is None
    with_check, without = (call["args"] for call in fake_claude.calls)
    at = with_check.index("--settings")
    assert set(json.loads(with_check[at + 1])["hooks"]) == {"PostToolUse", "Stop"}
    # Claude itself gets the same in both.
    assert with_check[:at] + with_check[at + 2 :] == without


def test_a_failed_call_was_not_checked(fake_claude, monkeypatch):
    failed = result(is_error=True, result="API Error: 529 Overloaded")
    transcript = checked(fake_claude, monkeypatch, [], *SENT_BACK_ONCE, failed)
    assert (transcript.outcome, transcript.check, transcript.draft()) == (Outcome.ERROR, None, None)


@pytest.mark.parametrize(
    ("setup", "server", "why"),
    [
        ("single", "platform", ""),
        ("checked", "copilot", ""),
        ("checked", "platform", "SERVER=copilot"),
        ("split", "copilot", "not 'split'"),
    ],
)
def test_a_setup_that_cannot_be_used_is_refused(setup, server, why):
    assert (why in bad_setup(setup, server)) and bool(why) == bool(bad_setup(setup, server))


def test_a_result_the_check_did_not_see_is_told(fake_claude, monkeypatch):
    transcript = checked(fake_claude, monkeypatch, ["sent back", "ok"], *SENT_BACK_ONCE, result())
    assert transcript.check.failed == "failed: it didn't see every result"


def test_a_draft_that_was_cut_off_stays_cut_off(fake_claude, monkeypatch):
    cut = request(text("It is"), stop="max_tokens")
    events = [*cut, *request(text(" 5.")), feedback("no label"), *request(text("5.")), result()]
    transcript = checked(fake_claude, monkeypatch, ["sent back", "ok"], *events)
    assert transcript.draft().stop_reason == "max_tokens"
    assert transcript.stop_reason == "end_turn"  # the answer that replaced it is whole


def test_an_answer_that_is_cut_off_after_it_was_sent_back_stays_cut_off(fake_claude, monkeypatch):
    cut = [*request(text("It is"), stop="max_tokens"), *request(text(" 5."))]
    events = [*request(text("It is 5.")), feedback("no label"), *cut, result()]
    transcript = checked(fake_claude, monkeypatch, ["sent back", "ok"], *events)
    assert (transcript.stop_reason, transcript.draft().stop_reason) == ("max_tokens", "end_turn")


def test_a_draft_has_no_cost_when_a_request_was_not_seen(fake_claude, monkeypatch):
    # The prices do explain the whole: 9000 * 2 + 201 * 10.
    done = result(modelUsage=model_usage(9000, 201), total_cost_usd=0.02001)
    transcript = checked(
        fake_claude, monkeypatch, ["sent back", "ok"], *SENT_BACK_ONCE, done, results=1
    )
    assert transcript.tokens_differ and transcript.cost_usd == 0.02001
    assert transcript.draft().cost_usd is None
