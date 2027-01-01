"""Comparisons on the connected lake, graded against an investigation's own reference."""

import asyncio
import datetime as dt
import json
import os

import pytest
from copilot import gaps
from copilot.sql_tool import connect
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


@pytest.fixture(scope="module")
def warned(platform, graph):  # noqa: F811
    """The codes and texts of the warnings of a few calls."""
    server = on_graph(mcp_server("copilot", DEPLOYMENT, platform), graph)
    september = {"start": "2026-09-01", "end": "2026-09-30"}
    october = {"start": "2026-10-05", "end": "2026-10-18"}
    asked = {
        "purchases": ("run_metric_query", {"metrics": ["purchases_revenue"]} | september),
        "billed": ("run_metric_query", {"metrics": ["gross_billed_revenue"]} | september),
        "clicks": ("compare_periods", {"metric": "product_clicks"} | october),
        "views": (
            "run_metric_query",
            {"metrics": ["product_page_views"], "start": "2026-08-25", "end": "2026-09-30"},
        ),
        "later": (
            "run_metric_query",
            {"metrics": ["net_revenue"], "start": "2026-11-01", "end": "2026-11-30"},
        ),
        "sql": ("run_sql", {"sql": "SELECT count(*) FROM core_metrics.revenue_events"}),
        "arr": ("run_sql", {"sql": "SELECT * FROM core_metrics.subscription_days"}),
    }

    async def ask():
        params = StdioServerParameters(
            command=server.command, args=server.args, env=dict(os.environ) | server.env
        )
        async with stdio_client(params) as streams, ClientSession(*streams) as session:
            await session.initialize()
            return {n: await session.call_tool(*call) for n, call in asked.items()}

    return {n: json.loads(result.content[0].text) for n, result in asyncio.run(ask()).items()}


def test_the_gaps_and_the_changed_count_are_said(warned):
    about = {"days_missing", "counting_changed"}
    texts = {
        name: [w["message"] for w in result["warnings"] if w["code"] in about]
        for name, result in warned.items()
        if name != "arr"
    }
    europe = "no one-off purchases of Acme Europe GmbH from 2026-09-28 to 2026-09-30"
    assert [europe in text for text in texts["purchases"]] == [True]
    assert [europe in text for text in texts["sql"]] == [True]
    assert ["no clicks at all from 2026-10-13 to 2026-10-15" in t for t in texts["clicks"]] == [
        True
    ]
    assert ["Since 2026-09-01" in text for text in texts["views"]] == [True]
    assert texts["billed"] == texts["later"] == []


def test_a_gap_comes_with_how_far_it_goes(warned):
    """What Ajay asked by hand about Acme Europe's purchases (ADR-0046)."""
    [text] = [w["message"] for w in warned["purchases"]["warnings"] if w["code"] == "days_missing"]
    kinds = text.split("Other kinds of rows of Acme Europe GmbH came every day: ")[1].split(";")[0]
    assert "card_payment" in kinds and "invoice_line" in kinds
    units = "One-off purchases of other business units came on some days, and not daily otherwise: "
    assert f"{units}Acme Americas Inc., Acme India Pvt. Ltd. One-off" in text
    assert "for each country that had some: AT, CH, DE," in text
    assert "Clicks of Acme Europe GmbH in core_metrics.product_events: came every day" in text
    [text] = [w["message"] for w in warned["clicks"]["warnings"] if w["code"] == "days_missing"]
    assert "One-off purchases in core_metrics.revenue_events: came every day" in text


def test_every_check_runs_on_the_lake(platform):  # noqa: F811
    """Also those of a kind that has no gap: a wrong column would only be named in an answer."""
    assert gaps.problems(platform.daily_rows) == []
    days = dt.date(2026, 9, 28), dt.date(2026, 9, 30)
    con = connect(platform.data_dir)
    for kind in platform.daily_rows:
        for part in ("Acme Europe GmbH", None):
            gap = gaps.Gap(kind["name"], kind["tables"][0], part, *days)
            looked = gaps.look(con, platform.daily_rows, kind, gap)
            assert looked and not [text for text in looked if "Couldn't" in text]
    con.close()


def test_the_table_behind_arr_is_closed_to_sql(warned):
    assert "error" in warned["arr"]


def test_the_planted_fall_is_in_the_numbers(calls):
    purchases, clicks = (json.loads(call.result) for call in calls[:2])
    assert purchases["total"]["change"] < 0
    [europe] = [
        part
        for part in clicks["by"]["product_event__org_name"]["parts"]
        if part["part"] == "Acme Europe GmbH"
    ]
    assert [side for _, side in europe["weeks"]] == ["below"] * 3
