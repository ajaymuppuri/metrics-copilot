"""Comparisons on the connected lake, graded against an investigation's own reference."""

import asyncio
import json
import os

import pytest
from evals.agent import mcp_server
from evals.extract import Extraction
from evals.grade import Reason, Verdict, grade, queries
from evals.spec import load_evals
from evals.transcript import Outcome, ToolCall, Transcript
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from test_copilot_lake import DEPLOYMENT, graph, on_graph, platform  # noqa: F401 - fixtures

from evals import reference

pytestmark = pytest.mark.filterwarnings("ignore:.*not the pinned:UserWarning")
PERIODS = {"start": "2026-12-07", "end": "2026-12-27", "before_start": "2026-11-16"}
PERIODS |= {"before_end": "2026-12-06"}
EUROPE = ["{{ Dimension('revenue__org_name') }} = 'Acme Europe GmbH'"]
CALLS = [
    ("compare_periods", {"metric": "purchases_revenue", "where": EUROPE} | PERIODS),
    ("compare_periods", {"metric": "product_clicks"} | PERIODS),  # split by unit
    ("run_sql", {"sql": "SELECT * FROM core_metrics.product_changes"}),
]


@pytest.fixture(scope="module")
def calls(platform, graph):  # noqa: F811
    server = on_graph(mcp_server("copilot", DEPLOYMENT, platform), graph)

    async def ask():
        params = StdioServerParameters(
            command=server.command, args=server.args, env=dict(os.environ) | server.env
        )
        async with stdio_client(params) as streams, ClientSession(*streams) as session:
            await session.initialize()
            results = [await session.call_tool(name, given) for name, given in CALLS]
        return [
            ToolCall(name=name, input=given, result=r.content[0].text, is_error=r.is_error)
            for (name, given), r in zip(CALLS, results, strict=True)
        ]

    return asyncio.run(ask())


def test_two_comparisons_and_the_releases_give_what_the_answer_rests_on(platform, calls):  # noqa: F811
    [eval] = [e for e in load_evals(DEPLOYMENT) if e.id == "why-purchases-acme-europe-december"]
    metrics, results = reference.run(platform, queries(eval))

    def graded(some):
        transcript = Transcript(
            question=eval.question,
            model="m",
            outcome=Outcome.COMPLETED,
            stop_reason="end_turn",
            tool_calls=some,
        )
        said = Extraction(behaviour="answer", metrics_claimed=[])
        return grade(eval, transcript, said, metrics, results, platform.tables)

    assert graded(calls).correctness == Verdict.PASS
    assert graded(calls[:1] + calls[2:]).reason == Reason.WRONG_METRIC
    assert graded(calls[:2]).reason == Reason.NO_QUERY


def test_the_planted_fall_is_in_the_numbers(calls):
    purchases, clicks = (json.loads(call.result) for call in calls[:2])
    assert purchases["total"]["change"] < 0
    [europe] = [
        part
        for part in clicks["by"]["product_event__org_name"]["parts"]
        if part["part"] == "Acme Europe GmbH"
    ]
    assert [side for _, side in europe["weeks"]] == ["below"] * 3
