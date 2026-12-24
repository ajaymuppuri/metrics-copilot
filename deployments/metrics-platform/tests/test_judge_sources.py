"""The right sources the judge is given, read from the connected platform's definitions."""

from pathlib import Path

import pytest
from evals.judge import describe_sources
from evals.platform import find
from evals.spec import Eval


@pytest.fixture(scope="module")
def platform():
    return find(Path(__file__).resolve().parents[1])


def sources(platform, reference):
    eval = Eval(
        id="an-eval",
        question="A question?",
        category="metric",
        behaviour="answer",
        reference=reference,
        why="A test.",
        status="draft",
    )
    return describe_sources(platform, eval)


def test_a_metric_query_gives_its_names_currency_and_table(platform):
    [source] = sources(platform, {"metrics": ["chargebacks_opened", "refunds"]})
    assert source == {
        "metrics": [
            {
                "name": "chargebacks_opened",
                "label": "Chargebacks opened",
                "synonyms": ["disputes"],
                "currency": None,
                "type": "simple",
            },
            {
                "name": "refunds",
                "label": "Refunds",
                "synonyms": ["refund"],
                "currency": "EUR",
                "type": "simple",
            },
        ],
        "tables": ["core_metrics.daily_revenue"],
    }


def test_an_experiment_gives_its_key_its_metrics_and_table(platform):
    [source] = sources(platform, {"experiment": "pricing_button_text"})
    assert source["experiment"] == "pricing_button_text"
    assert [metric["name"] for metric in source["metrics"]] == [
        "experiment_conversion_rate",
        "experiment_conversions",
        "experiment_excluded_visitors",
        "experiment_visitors",
    ]
    assert source["tables"] == ["core_metrics.experiment_visitors"]


def test_accepted_queries_keep_their_order(platform):
    got = sources(platform, [{"metrics": ["net_revenue"]}, {"metrics": ["refunds"]}])
    assert [source["metrics"][0]["name"] for source in got] == ["net_revenue", "refunds"]
    assert got[0]["metrics"][0]["currency"] == "EUR"
