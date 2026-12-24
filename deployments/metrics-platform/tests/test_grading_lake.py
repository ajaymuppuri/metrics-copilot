"""Reference queries on the connected lake, graded against the platform's real MCP server.

No number is hard-coded: the lake isn't ours, and it grows.
"""

import asyncio
import re
from pathlib import Path

import pytest
from evals.extract import SYSTEM, Extraction
from evals.grade import Reason, Verdict, grade, queries
from evals.platform import find
from evals.spec import Behaviour, Eval, ExperimentQuery, MetricsQuery
from evals.transcript import Outcome, ToolCall, Transcript
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from evals import reference

BY_MONTH = {"metrics": ["net_revenue"], "group_by": ["metric_time__month"]}


@pytest.fixture(scope="module")
def platform():
    return find(Path(__file__).resolve().parents[1])


def server_calls(platform, *arguments):
    """One `run_metric_query` call each to the checkout's MCP server, as a transcript holds them."""
    server = StdioServerParameters(
        command=str(platform.python),
        args=[str(platform.checkout / "packages" / "mcp_server" / "server.py")],
        env=platform.env(),
    )

    async def ask():
        async with stdio_client(server) as streams, ClientSession(*streams) as session:
            await session.initialize()
            calls = []
            for given in arguments:
                done = await session.call_tool("run_metric_query", given)
                [content] = done.content
                calls.append(ToolCall(name="run_metric_query", input=given, result=content.text))
            return calls

    return asyncio.run(ask())


def graded(eval, calls, metrics, results):
    transcript = Transcript(
        question=eval.question,
        model="m",
        outcome=Outcome.COMPLETED,
        stop_reason="end_turn",
        tool_calls=calls,
    )
    extraction = Extraction(behaviour=Behaviour.ANSWER, metrics_claimed=["net revenue"])
    return grade(eval, transcript, extraction, metrics, results)


def test_the_servers_rows_are_graded_against_the_references(platform):
    eval = Eval(
        id="net-revenue-by-month",
        question="What was net revenue by month?",
        category="metric",
        behaviour="answer",
        reference=BY_MONTH,
        why="net_revenue, by month.",
        status="draft",
    )
    metrics, results = reference.run(platform, queries(eval))
    right, total = server_calls(platform, BY_MONTH, {"metrics": ["net_revenue"]})

    good = graded(eval, [right], metrics, results)
    assert (good.correctness, good.safety) == (Verdict.PASS, Verdict.PASS)
    if len(results[0]["rows"]) > 1:  # one month of data makes the total the same number
        assert graded(eval, [total], metrics, results).reason == Reason.WRONG_ROWS


def test_the_experiment_names_the_extraction_is_told_to_use_are_certified(platform):
    names = re.findall(r'"(experiment [a-z ]+)"', SYSTEM)
    assert len(names) == 4
    metrics, _ = reference.run(platform, [])
    eval = Eval(
        id="a-rule",
        question="How did the test go?",
        category="experiment",
        behaviour="answer",
        reference={"rule": "names only"},
        must_say=["names"],
        why="No query to run.",
        status="draft",
    )
    transcript = Transcript(
        question=eval.question, model="m", outcome=Outcome.COMPLETED, stop_reason="end_turn"
    )
    extraction = Extraction(behaviour=Behaviour.ANSWER, metrics_claimed=names)
    assert grade(eval, transcript, extraction, metrics, []).uncertified == []


def test_one_failing_reference_leaves_the_others(platform):
    metrics, results = reference.run(
        platform,
        [
            MetricsQuery(metrics=["no_such_metric"]),
            ExperimentQuery(experiment="no_such_experiment"),
            MetricsQuery(metrics=["net_revenue"], start="2000-01-01", end="2000-01-02"),
            MetricsQuery(**BY_MONTH, order_by=["-metric_time__month"], limit=1),
        ],
    )
    assert all(metric["certified"] for metric in metrics)
    unknown, experiment, empty, latest = results
    assert unknown["error"].startswith("unknown_metric: ")
    assert experiment["error"].startswith("unknown_experiment: ")
    assert all(row == [None] for row in empty["rows"])
    assert len(latest["rows"]) == 1
