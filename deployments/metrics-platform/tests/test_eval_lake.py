"""The eval lake holds the numbers worked out by hand in metrics-platform's fixture READMEs.

`make test` builds the lake first and says where it and the checkout are.
"""

import json
import os
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[3]
CHECKOUT = Path(os.environ.get("METRICS_PLATFORM_DIR", ROOT / "data" / "platform"))
LAKE = Path(os.environ.get("EVAL_LAKE_DIR", ROOT / "data" / "eval-lake"))
TABLES = yaml.safe_load((Path(__file__).resolve().parents[1] / "source.yaml").read_text())["tables"]

# Runs in the checkout's own Python: the queries the platform's tools would make.
QUERIES = """
import json, sys
from metrics_api.service import MetricQuery, MetricsService

service = MetricsService()
org_a_in_de = (
    "{{ Dimension('revenue__org_id') }} = 'org_a'",
    "{{ Dimension('revenue__country_code') }} = 'DE'",
)
queries = {
    "total": MetricQuery(metrics=("net_revenue",)),
    "by_day": MetricQuery(
        metrics=("net_revenue",), group_by=("metric_time__day",), order_by=("metric_time__day",)
    ),
    "org_a_in_de": MetricQuery(metrics=("net_revenue",), where=org_a_in_de),
    "chargeback_rate": MetricQuery(metrics=("chargeback_rate",)),
}
out = {name: service.run(query).rows for name, query in queries.items()}
out["experiment"] = service.experiment_results("pricing_button_text")
with service._connect() as con:
    out["row_counts"] = {
        table: con.execute(f"SELECT count(*) FROM lake.{table}").fetchone()[0]
        for table in sys.argv[1:]
    }
print(json.dumps(out))
"""


@pytest.fixture(scope="module")
def results():
    env = {
        **os.environ,
        "PYTHONPATH": str(CHECKOUT / "packages"),
        "METRICS_DATA_DIR": str(LAKE),
        "METRICS_DBT_TARGET": str(CHECKOUT / "dbt" / "target"),
        "DO_NOT_TRACK": "1",
    }
    done = subprocess.run(
        [str(CHECKOUT / ".venv" / "bin" / "python"), "-c", QUERIES, *TABLES],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stderr[-3000:]
    return json.loads(done.stdout)


def test_net_revenue_in_total_and_by_day(results):
    assert results["total"] == [[4633.89]]
    assert [(day[:10], value) for day, value in results["by_day"]] == [
        ("2026-11-01", 4641.09),
        ("2026-11-02", -6.00),
        ("2026-11-03", -1.20),
    ]


def test_net_revenue_for_org_a_in_germany(results):
    # a1: 49.00 - 9.80 + 20.00 = 59.20; a6: 4,990.00 - 499.00 = 4,491.00
    assert results["org_a_in_de"] == [[4550.20]]


def test_chargeback_rate(results):
    assert results["chargeback_rate"] == [[pytest.approx(2 / 6)]]


def test_experiment_results(results):
    experiment = results["experiment"]
    assert [(v["variant"], v["visitors"], v["conversions"]) for v in experiment["variants"]] == [
        ("control", 5, 3),
        ("try_it_free", 4, 3),
    ]
    assert experiment["excluded_visitors"] == 1


def test_row_counts(results):
    assert results["row_counts"] == {
        "core_metrics.revenue_events": 24,
        "core_metrics.daily_revenue": 10,
        "core_metrics.experiment_visitors": 10,
    }
