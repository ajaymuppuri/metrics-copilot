"""`compare_periods` on the connected lake: it agrees with the platform's own metric queries."""

import asyncio
import datetime as dt
import json
import os
from dataclasses import replace

import pytest
from copilot import query_log
from copilot.compare import compare
from copilot.context import certified_metrics
from evals.agent import mcp_server
from evals.spec import MetricsQuery
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from test_copilot_lake import DEPLOYMENT, graph, on_graph, platform  # noqa: F401 - fixtures

from evals import reference

pytestmark = pytest.mark.filterwarnings("ignore:.*not the pinned:UserWarning")
NOVEMBER = {"start": "2026-11-01", "end": "2026-11-07"}
DAY = "metric_time__day"
LATER = {"start": "2026-11-08", "end": "2026-11-14"}
# Compared through the copilot's server, one for each way a comparison can go: a formula and a metric
# of another table, each with its breakdowns, and two in total only. The server does the same for
# every metric, so the others are compared without it, in the next test.
SPLIT = {"net_revenue", "experiment_visitors"}
SERVED = SPLIT | {"refunds", "product_clicks"}
RATES = {"chargeback_rate", "experiment_conversion_rate", "annual_recurring_revenue"}


@pytest.fixture(scope="module")
def answers(platform, graph, tmp_path_factory):  # noqa: F811
    """The server's comparisons and refusals by metric, and the log of its queries."""
    log = tmp_path_factory.mktemp("log") / "queries.jsonl"
    server = on_graph(mcp_server("copilot", DEPLOYMENT, platform), graph)
    server = replace(server, env=server.env | {query_log.VARIABLE: str(log)})
    days = {"start": "2026-12-01", "end": "2026-12-29"}
    days |= {"before_start": "2026-11-01", "before_end": "2026-11-29"}
    calls = {name: {"metric": name} | LATER for name in sorted(SERVED | RATES)}
    calls["december"] = {"metric": "net_revenue"} | days

    async def ask():
        params = StdioServerParameters(
            command=server.command, args=server.args, env=dict(os.environ) | server.env
        )
        found = {}
        async with stdio_client(params) as streams, ClientSession(*streams) as session:
            await session.initialize()
            for name, arguments in calls.items():
                result = await session.call_tool("compare_periods", arguments)
                found[name] = json.loads(result.content[0].text)
        return found

    return asyncio.run(ask()), [json.loads(line) for line in log.read_text().splitlines()]


@pytest.mark.slow(
    seconds=120, why="eight calls through the copilot's server, which all tests here share"
)
def test_a_comparison_has_the_numbers_of_the_platforms_own_queries(platform, answers):  # noqa: F811
    compared, _ = answers
    asked = [
        (name, by, side, period)
        for name in sorted(SERVED)
        for by in (None, *(compared[name]["by"] if name in SPLIT else ()))
        for side, period in (("before", NOVEMBER), ("after", LATER))
    ]
    # Straight from the platform: its server isn't what is tested, and is asked far faster so.
    _, own = reference.run(
        platform,
        [
            MetricsQuery(metrics=[name], group_by=[by] if by else [], **period)
            for name, by, _, period in asked
        ],
    )
    split = set()
    for (name, by, side, _), direct in zip(asked, own, strict=True):
        column = direct["columns"].index(name)
        if by is None:
            [row] = direct["rows"] or [[0]]
            assert compared[name]["total"][side] == pytest.approx(row[column] or 0), name
            continue
        split.add(by)
        parts = {p["part"]: p[side] for p in compared[name]["by"][by]["parts"]}
        left_out = compared[name]["by"][by].get("smaller_changes_left_out", 0)
        rows = {row[direct["columns"].index(by)]: row[column] or 0 for row in direct["rows"]}
        assert len(rows.keys() - parts.keys()) <= left_out
        for part, value in parts.items():
            assert value == pytest.approx(rows.get(part, 0)), (name, by, part)
    assert {"revenue__plan_tier", "revenue__org_name"} <= split
    assert not {"revenue__org_id", "revenue__parent_org_id"} & split


def test_every_metrics_daily_values_add_up_to_its_total(platform, graph):  # noqa: F811
    """What a comparison rests on, for all metrics that can be compared, in three queries."""
    certified = certified_metrics(graph)
    names = [name for name, metric in certified.items() if metric["additive"]]
    assert certified.keys() - names == RATES
    periods = [
        tuple(dt.date.fromisoformat(period[end]) for end in ("start", "end"))
        for period in (NOVEMBER, LATER)
    ]
    _, [daily, *totals] = reference.run(
        platform,
        [
            MetricsQuery(metrics=names, group_by=[DAY], start=periods[0][0], end=periods[1][1]),
            *(MetricsQuery(metrics=names, **period) for period in (NOVEMBER, LATER)),
        ],
    )
    day = daily["columns"].index(DAY)

    async def ask(query):
        [name] = query["metrics"]
        at = daily["columns"].index(name)
        rows = [r for r in daily["rows"] if query["start"] <= r[day][:10] <= query["end"]]
        return {"columns": [DAY, name], "rows": [[row[day], row[at]] for row in rows]}

    for name in names:
        total = asyncio.run(compare(ask, name, [], *periods))["total"]
        own = [(t["rows"] or [[0] * len(names)])[0][t["columns"].index(name)] or 0 for t in totals]
        assert [total["before"], total["after"]] == pytest.approx(own), name
        assert any(own), name


def test_yearly_plans_and_purchases_fell_in_december(answers):
    """What the eval `why-net-revenue-december` rests on."""
    compared, _ = answers
    result = compared["december"]
    by = {part["part"]: part for part in result["by"]["revenue__billing_interval"]["parts"]}
    assert by["annual"]["change"] < 0 < by["monthly"]["change"]
    assert result["total"]["change"] < 0


def test_a_rate_is_refused(answers):
    compared, _ = answers
    refused = {name for name, result in compared.items() if "error" in result}
    assert refused == RATES
    assert {compared[name]["error"]["code"] for name in RATES} == {"not_additive"}


def test_a_comparison_is_one_line_in_the_log_with_all_its_sql(answers):
    _, lines = answers
    [line] = [
        line
        for line in lines
        if line["tool"] == "compare_periods"
        and line["arguments"]["metric"] == "net_revenue"
        and "before_start" not in line["arguments"]
    ]
    assert line["status"] == "ok"
    assert line["sql"].upper().count("SELECT") > 5
    [rate] = [line for line in lines if line["arguments"].get("metric") == "chargeback_rate"]
    assert (rate["status"], rate["error"]) == ("refused", "not_additive")
