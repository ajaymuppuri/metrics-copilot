"""References for `run_sql` on the connected lake: the check, the sources and the same rows."""

from pathlib import Path

import pytest
from evals.grade import same_table
from evals.judge import describe_sources
from evals.platform import find
from evals.reference_check import check
from evals.spec import Eval, SqlQuery

from evals import reference

EVENTS = "core_metrics.revenue_events"
DAY = "metric_time__day"


@pytest.fixture(scope="module")
def platform():
    return find(Path(__file__).resolve().parents[1])


def _eval(id, *references):
    return Eval(
        id=id,
        question="How many?",
        category="sql",
        behaviour="answer",
        reference=list(references),
        why="Because.",
        status="draft",
    )


def test_a_reference_runs_under_the_same_rules_as_claudes_queries(platform):
    count = {"sql": f"SELECT count(*) FROM {EVENTS} WHERE event_type = 'refund'"}
    evals = [
        _eval("count", count, {"metrics": ["net_revenue"]}),
        _eval("base", {"sql": "SELECT * FROM base.accounts"}),
        _eval("distinct", {"sql": f"SELECT count(DISTINCT account_id) FROM {EVENTS}"}),
        _eval("long", {"sql": f"SELECT event_id FROM {EVENTS}"}),
        _eval("none", {"sql": f"SELECT event_id FROM {EVENTS} WHERE event_type = 'no such'"}),
    ]
    report = check(platform, evals)
    assert report.passed == ["count"]
    assert "table_not_allowed" in report.failed["base"]
    assert "calculation_not_allowed" in report.failed["distinct"]
    assert "the tool's cap" in report.failed["long"]
    assert "no rows" in report.failed["none"]


def test_results_and_sources_keep_the_order_of_the_queries(platform):
    last = {"metrics": ["net_revenue"], "group_by": [DAY], "order_by": [f"-{DAY}"], "limit": 1}
    count = {"sql": f"SELECT count(*) AS n FROM {EVENTS}"}
    mixed = _eval("one", count, {"metrics": ["refunds"]}, last)
    _, [rows, metric, day] = reference.run(platform, mixed.reference)
    assert (rows["columns"], metric["columns"]) == (["n"], ["refunds"])
    assert (day["columns"], len(day["rows"])) == ([DAY, "net_revenue"], 1)  # the limit holds
    of_rows, of_metric, of_day = describe_sources(platform, mixed)
    assert of_rows == {"metrics": [], "tables": [EVENTS]}
    assert [m["name"] for m in of_metric["metrics"]] == ["refunds"]
    assert [m["name"] for m in of_day["metrics"]] == ["net_revenue"]


def test_a_day_from_date_trunc_and_a_quoted_table_count_too(platform):
    schema, name = EVENTS.split(".")
    by_day = "SELECT {0}, count(*) FROM {1} WHERE event_type = 'refund' GROUP BY {0}"
    days = _eval(
        "days",
        {"sql": by_day.format("event_date", f'"{schema}"."{name}"')},
        {"sql": by_day.format("date_trunc('day', event_date)", EVENTS)},
    )
    _, [plain, cut] = reference.run(platform, days.reference)
    assert plain["rows"]
    assert same_table(plain, cut)
    assert [source["tables"] for source in describe_sources(platform, days)] == [[EVENTS]] * 2


def test_the_same_sum_written_another_way_is_the_same_table(platform):
    by_type = "SELECT {} FROM {} WHERE event_type IN ('refund', 'credit') GROUP BY event_type"
    queries = [
        SqlQuery(sql=by_type.format(columns, EVENTS))
        for columns in ("event_type, sum(amount_eur)", "count(*), sum(amount_eur) AS x, event_type")
    ]
    _, [one, other] = reference.run(platform, queries)
    assert same_table(one, other)
    assert not same_table(other, one)  # which lacks the count
