"""`compare_periods` on the connected lake: it agrees with the platform's own metric queries."""

import asyncio
import json
import os
from dataclasses import replace

import pytest
from copilot import query_log
from copilot.context import certified_metrics
from evals.agent import mcp_server
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from test_copilot_lake import DEPLOYMENT, graph, on_graph, platform  # noqa: F401 - fixtures

pytestmark = pytest.mark.filterwarnings("ignore:.*not the pinned:UserWarning")
NOVEMBER = {"start": "2026-11-01", "end": "2026-11-07"}
LATER = {"start": "2026-11-08", "end": "2026-11-14"}
# Split by each breakdown too: a formula, and a metric of the other table. The rest in total only.
SPLIT = {"net_revenue", "experiment_visitors"}
RATES = {"chargeback_rate", "experiment_conversion_rate", "annual_recurring_revenue"}


@pytest.fixture(scope="module")
def answers(platform, graph, tmp_path_factory):  # noqa: F811
    """For each metric that can be compared, the comparison and the platform's own numbers, and the
    log of the queries.
    """
    log = tmp_path_factory.mktemp("log") / "queries.jsonl"
    server = on_graph(mcp_server("copilot", DEPLOYMENT, platform), graph)
    server = replace(server, env=server.env | {query_log.VARIABLE: str(log)})
    metrics = certified_metrics(graph)

    async def ask():
        params = StdioServerParameters(
            command=server.command, args=server.args, env=dict(os.environ) | server.env
        )
        found = {}
        async with stdio_client(params) as streams, ClientSession(*streams) as session:
            await session.initialize()

            async def call(tool, arguments):
                result = await session.call_tool(tool, arguments)
                return json.loads(result.content[0].text)

            for name, metric in metrics.items():
                compared = await call("compare_periods", {"metric": name} | LATER)
                own = {}
                if metric["additive"]:
                    for by in [None, *(compared["by"] if name in SPLIT else ())]:
                        for period in (NOVEMBER, LATER):
                            query = {"metrics": [name]} | ({"group_by": [by]} if by else {})
                            own[by, period["start"]] = await call(
                                "run_metric_query", query | period
                            )
                found[name] = compared, own
            days = {"start": "2026-12-01", "end": "2026-12-29"}
            days |= {"before_start": "2026-11-01", "before_end": "2026-11-29"}
            found["december"] = await call("compare_periods", {"metric": "net_revenue"} | days), {}
        return found

    return asyncio.run(ask()), [json.loads(line) for line in log.read_text().splitlines()]


def test_a_comparison_has_the_numbers_of_the_platforms_own_queries(answers):
    compared, _ = answers
    split = set()
    for name in compared.keys() - RATES - {"one day"}:
        result, own = compared[name]
        for (by, start), direct in own.items():
            side = "before" if start == NOVEMBER["start"] else "after"
            column = direct["columns"].index(name)
            if by is None:
                [row] = direct["rows"] or [[0]]
                assert result["total"][side] == pytest.approx(row[column] or 0), name
                continue
            split.add(by)
            parts = {p["part"]: p[side] for p in result["by"][by]["parts"]}
            left_out = result["by"][by].get("smaller_changes_left_out", 0)
            rows = {row[direct["columns"].index(by)]: row[column] or 0 for row in direct["rows"]}
            assert len(rows.keys() - parts.keys()) <= left_out
            for part, value in parts.items():
                assert value == pytest.approx(rows.get(part, 0)), (name, by, part)
    assert {"revenue__plan_tier", "revenue__org_name"} <= split
    assert not {"revenue__org_id", "revenue__parent_org_id"} & split


def test_yearly_plans_and_purchases_fell_in_december(answers):
    """What the eval `why-net-revenue-december` rests on."""
    compared, _ = answers
    result, _ = compared["december"]
    by = {part["part"]: part for part in result["by"]["revenue__billing_interval"]["parts"]}
    assert by["annual"]["change"] < 0 < by["monthly"]["change"]
    assert result["total"]["change"] < 0


def test_a_rate_is_refused(answers):
    compared, _ = answers
    refused = {name for name, (result, _) in compared.items() if "error" in result}
    assert refused == RATES
    assert {compared[name][0]["error"]["code"] for name in RATES} == {"not_additive"}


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
