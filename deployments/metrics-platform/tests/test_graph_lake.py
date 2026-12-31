"""The knowledge graph of the connected metrics-platform checkout.

The counts are worked out by hand from metrics-platform's dbt YAML at the pinned commit.
"""

import json
from collections import Counter
from pathlib import Path

import duckdb
import pytest
from copilot.graph import build
from copilot.teams import team_names
from evals.platform import find
from evals.platform_diff import lake_columns

# 11 revenue metrics, 4 experiment metrics and 2 product metrics.
METRICS = 11 + 4 + 2 + 1
# daily_revenue's 13 measures (card_payments, chargeback_fees_eur, chargebacks_lost,
# chargebacks_opened, chargebacks_won, credits_eur, discounts_eur, gross_billed_eur,
# invoice_lines, lost_chargebacks_eur, purchases, purchases_eur, refunds_eur) and
# experiment_visitors' 3 (conversions, excluded_visitors, visitors) and product_events' 2 (clicks,
# page_views).
MEASURES = 13 + 3 + 2 + 1
# docs/adr/ holds 0001 to 0014.
RECORDS = 16


def rows(path):
    with duckdb.connect(str(path), read_only=True) as con:
        return (
            con.execute("SELECT * FROM nodes ORDER BY id").fetchall(),
            con.execute("SELECT * FROM edges ORDER BY src, dst, kind").fetchall(),
        )


DEPLOYMENT = Path(__file__).resolve().parents[1]
TERMS = DEPLOYMENT / "glossary.yaml"
LINKS = DEPLOYMENT / "relationships.yaml"


@pytest.fixture(scope="module")
def platform():
    return find(DEPLOYMENT)


@pytest.fixture(scope="module")
def graph(platform, tmp_path_factory):
    path = tmp_path_factory.mktemp("graph") / "context.duckdb"
    build(platform, path, TERMS, LINKS)
    return rows(path)


def used_by(graph, metric):
    return {dst for src, dst, kind, *_ in graph[1] if src == metric and kind == "uses_metric"}


def test_the_metrics_measures_and_tables(graph):
    kinds = [node[2] for node in graph[0]]
    assert kinds.count("metric") == METRICS
    assert kinds.count("measure") == MEASURES
    assert {node[0] for node in graph[0] if node[2] == "table"} == {
        "table:core_metrics.revenue_events",
        "table:core_metrics.daily_revenue",
        "table:core_metrics.experiment_visitors",
        "table:core_metrics.product_events",
        "table:core_metrics.product_changes",
        "table:core_metrics.subscription_days",
    }


def test_the_links_by_kind(graph):
    kinds = Counter(edge[2] for edge in graph[1])
    assert (
        kinds["has_dimension"] == 11 * 10 + 4 * 3 + 2 * 8 + 9
    )  # revenue, experiments, product, ARR
    # Every column of revenue_events, daily_revenue, experiment_visitors, product_events and
    # product_changes, and of subscription_days, which only ARR reads.
    assert kinds["has_column"] == 17 + 30 + 8 + 12 + 6 + 13
    assert kinds["moved_by"] == 10  # the entries of relationships.yaml
    assert kinds["reads_table"] == MEASURES + 1  # daily_revenue is built from revenue_events


def test_every_column_of_the_tables_has_a_description(graph, platform):
    """The columns come from the lake: the YAML could leave one out."""
    described = {node[0] for node in graph[0] if node[2] == "column" and node[4]}
    assert described == {f"column:{column}" for column in lake_columns(platform)}


def test_the_metrics_a_metric_is_made_of(graph):
    assert used_by(graph, "metric:net_revenue") == {
        "metric:gross_billed_revenue",
        "metric:purchases_revenue",
        "metric:discounts",
        "metric:credits",
        "metric:refunds",
        "metric:lost_chargebacks",
    }
    assert len(used_by(graph, "metric:chargeback_rate")) == 2


def test_net_revenue_leads_to_its_table(graph):
    edges = {(src, kind, dst) for src, dst, kind, *_ in graph[1]}
    measure = "measure:core_metrics_daily_revenue.gross_billed_eur"
    assert {
        ("metric:net_revenue", "uses_metric", "metric:gross_billed_revenue"),
        ("metric:gross_billed_revenue", "uses_measure", measure),
        (measure, "reads_table", "table:core_metrics.daily_revenue"),
    } <= edges


def test_the_decision_records(graph):
    records = [node for node in graph[0] if node[2] == "adr"]
    assert [node[0] for node in records] == [f"adr:{n:04}" for n in range(1, RECORDS + 1)]
    assert all(node[4] for node in records)  # each has a Decision section
    # The only descriptions of a metric, measure or table that name a record.
    assert [(src, dst) for src, dst, kind, *_ in graph[1] if kind == "explained_by"] == [
        ("metric:chargeback_rate", "adr:0008"),
        ("metric:net_revenue", "adr:0008"),
    ]


def test_there_is_no_raw_or_base_node(graph):
    assert not [node[0] for node in graph[0] if ":raw." in node[0] or ":base." in node[0]]


def test_the_glossary_terms(graph):
    terms = {node[0]: json.loads(node[5]) for node in graph[0] if node[2] == "term"}
    assert set(terms) == {"term:revenue", "term:conversion", "term:org"}
    # What `get_context` needs of a term: its other words, whether to ask, and the default reading.
    assert terms["term:org"]["also"] == ["orgs", "organisation", "organization"]
    assert {term for term, held in terms.items() if held["ask_back"]} == {"term:revenue"}
    defaults = [r["points_to"] for held in terms.values() for r in held["readings"] if r["default"]]
    assert defaults == ["revenue__org_id"]
    means = {(src, dst) for src, dst, kind, *_ in graph[1] if kind == "can_mean"}
    assert means == {
        ("term:revenue", "metric:net_revenue"),
        ("term:revenue", "metric:gross_billed_revenue"),
        ("term:conversion", "metric:experiment_conversion_rate"),
        ("term:conversion", "metric:experiment_conversions"),
        ("term:org", "dimension:revenue__org_id"),
        ("term:org", "dimension:revenue__parent_org_id"),
    }
    teams = {
        (src, dst): json.loads(held)["teams"]
        for src, dst, kind, _, held in graph[1]
        if kind == "can_mean"
    }
    assert set(teams) == means
    assert {edge: held for edge, held in teams.items() if held} == {
        ("term:revenue", "metric:net_revenue"): ["finance"],
        ("term:revenue", "metric:gross_billed_revenue"): ["sales"],
    }


def test_the_teams_and_what_they_own(platform, tmp_path):
    path = tmp_path / "context.duckdb"
    build(platform, path, TERMS, LINKS)
    with duckdb.connect(str(path), read_only=True) as con:
        assert team_names(con) == ["finance", "growth", "product", "sales"]
    owners = {src: dst for src, dst, kind, *_ in rows(path)[1] if kind == "owned_by"}
    # finance: card_payments, chargeback_fees, chargeback_rate, chargebacks_opened, credits,
    # lost_chargebacks, net_revenue, refunds. sales: discounts, gross_billed_revenue,
    # purchases_revenue, annual_recurring_revenue. growth: the 4 experiment metrics. product: product_clicks,
    # product_page_views. 8 + 4 + 4 + 2 = 18.
    assert Counter(owners.values()) == {
        "team:finance": 8,
        "team:sales": 4,
        "team:growth": 4,
        "team:product": 2,
    }
    assert len(owners) == METRICS
    assert owners["metric:net_revenue"] == "team:finance"
    assert owners["metric:gross_billed_revenue"] == "team:sales"


def test_what_can_move_what(graph):
    moved_by = {}
    for src, dst, kind, source, held in graph[1]:
        if kind == "moved_by":
            assert source == "relationships" and set(json.loads(held)) == {"why", "delay"}
            moved_by.setdefault(src, set()).add(dst)
    refundable = {"metric:gross_billed_revenue", "metric:purchases_revenue"}
    assert moved_by == {
        "metric:purchases_revenue": {"metric:product_clicks"},
        "metric:product_clicks": {"metric:product_page_views"},
        # The same metrics its formula adds and subtracts.
        "metric:net_revenue": used_by(graph, "metric:net_revenue"),
        "metric:refunds": refundable,
    }


def test_two_builds_give_the_same_rows(platform, graph, tmp_path):
    path = tmp_path / "context.duckdb"
    build(platform, path, TERMS, LINKS)
    build(platform, path, TERMS, LINKS)  # over the first
    assert rows(path) == graph
