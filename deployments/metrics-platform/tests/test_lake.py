"""The connected lake answers through the checkout's MetricsService.

No number is hard-coded: the lake isn't ours, and it grows. Without a lake these tests fail.
"""

from pathlib import Path

import pytest
from evals.platform import find

QUERIES = """
with service._connect() as con:
    columns = {
        table: [row[0] for row in con.execute(f"DESCRIBE lake.{table}").fetchall()]
        for table in sys.argv[1:]
    }
result = {
    "metrics": [m["name"] for m in service.list_metrics()],
    "net_revenue": service.run(MetricQuery(metrics=("net_revenue",))).rows,
    "columns": columns,
}
"""


@pytest.fixture(scope="module")
def platform():
    return find(Path(__file__).resolve().parents[1])


@pytest.fixture(scope="module")
def results(platform):
    return platform.run(QUERIES, *platform.tables)


def test_the_certified_metrics_are_listed(results):
    assert len(results["metrics"]) == 15


def test_net_revenue_is_one_row_that_is_not_null(results):
    [[value]] = results["net_revenue"]
    assert value is not None


def test_each_readable_table_has_a_schema(platform, results):
    assert list(results["columns"]) == list(platform.tables)
    assert all(results["columns"].values())
