"""`get_context` on the graph of the connected metrics-platform checkout."""

import json
from pathlib import Path

import duckdb
import pytest
from copilot import server as copilot
from copilot.context import get_context
from copilot.graph import build
from evals.platform import find

pytestmark = pytest.mark.filterwarnings("ignore:.*not the pinned:UserWarning")
DEPLOYMENT = Path(__file__).resolve().parents[1]
METRICS = 15


@pytest.fixture(scope="module")
def graph(tmp_path_factory):
    path = tmp_path_factory.mktemp("graph") / "context.duckdb"
    build(find(DEPLOYMENT), path, DEPLOYMENT / "glossary.yaml")
    return path


def ids(entries):
    return [entry["id"] for entry in entries]


def test_an_abbreviation_leads_to_the_metric_its_table_and_its_record(graph):
    result = get_context("What was NR last week?", graph)

    assert ids(result["matches"]) == ["metric:net_revenue"]
    assert {"table:core_metrics.daily_revenue", "adr:0008"} <= set(ids(result["related"]))
    # Of the long record, the formula and the dating of a lost chargeback are what matters.
    [record] = [e["description"] for e in result["related"] if e["id"] == "adr:0008"]
    assert "gross billed + purchases" in record
    assert "on the date of the original payment" in record
    assert "Acme" not in record


def test_the_tool_gives_it_as_json(graph, monkeypatch):
    monkeypatch.setattr("copilot.context.GRAPH", graph)
    answer = copilot.context_result({"question": "MRR"})

    assert not answer.is_error
    assert json.loads(answer.content[0].text) == get_context("MRR", graph)


def test_revenue_is_asked_back_with_both_readings(graph):
    result = get_context("What was our revenue?", graph)

    [term] = result["glossary"]
    assert term["ask_back"] is True
    assert {r["points_to"] for r in term["readings"]} == {"net_revenue", "gross_billed_revenue"}


def test_a_longer_match_takes_its_words(graph):
    result = get_context("What was net revenue?", graph)

    assert ids(result["matches"]) == ["metric:net_revenue"]
    assert "glossary" not in result


def test_an_unknown_word_leads_to_the_terms(graph):
    """Nobody listed "income", but Claude can see that it may mean the ambiguous "revenue"."""
    result = get_context("What was our income in November 2026?", graph)

    assert result["matches"] == []
    assert result["terms"] == ["conversion", "org", "revenue"]
    assert "with the same question, using that term in place of the word" in result["message"]


def test_a_term_is_left_out_when_its_reading_is_named(graph):
    """ "Sales" is another word for revenue, but the question says which revenue it means."""
    result = get_context("How did net revenue split across sales regions?", graph)

    assert ids(result["matches"]) == ["metric:net_revenue"]
    assert "glossary" not in result


def test_a_certified_metric_under_an_unknown_name_is_not_ruled_out(graph):
    result = get_context("How many chargebacks were opened in November 2026?", graph)

    assert result["matches"] == []
    assert "use one if it fits" in result["message"]


def test_an_a_b_test(graph):
    result = get_context("Is the A/B test winning?", graph)

    assert "metric:experiment_conversion_rate" in ids(result["matches"])


@pytest.mark.parametrize("question", ["What is our churn rate?", "MRR", ""])
def test_no_match_names_every_certified_metric(graph, question):
    result = get_context(question, graph)

    assert result["matches"] == []
    assert len(result["certified_metrics"]) == METRICS
    assert result["message"]


@pytest.mark.parametrize(
    ("question", "named"),
    [
        ("What is our monthly recurring revenue?", "monthly recurring revenue"),
        ("What is the average revenue per user?", "average revenue per user"),
        ("MRR", "monthly recurring revenue"),
        ("What was our net revenue retention?", "net revenue retention"),
    ],
)
def test_an_uncertified_metric_is_said_to_be_one(graph, question, named):
    """Without its name, "revenue" inside it would be asked back as net or gross."""
    result = get_context(question, graph)

    assert result["not_certified"] == [named]
    assert result["matches"] == []
    assert "glossary" not in result
    assert "terms" not in result
    assert len(result["certified_metrics"]) == METRICS
    assert "isn't a certified metric" in result["message"]


@pytest.mark.parametrize(
    ("question", "match"),
    [
        ("Show MRR and net revenue", "metric:net_revenue"),
        ("Our revenue and our MRR", "term:revenue"),
    ],
)
def test_the_rest_of_the_question_is_still_matched(graph, question, match):
    result = get_context(question, graph)

    assert ids(result["matches"]) == [match]
    assert result["not_certified"] == ["monthly recurring revenue"]
    assert "isn't a certified metric" in result["message"]


def test_a_dimension_alone_is_not_covered_by_a_metric(graph):
    result = get_context("What is churn by plan tier?", graph)

    assert ids(result["matches"]) == ["dimension:revenue__plan_tier"]
    assert len(result["certified_metrics"]) == METRICS
    assert result["message"]


def test_naming_every_metric_stays_small_and_the_same(graph):
    question = " ".join(get_context("", graph)["certified_metrics"])
    result = get_context(question, graph)

    assert len(result["matches"]) + len(result["related"]) <= 20
    assert result["truncated"] is True
    assert get_context(question, graph) == result


def test_dimensions_are_given_under_names_a_query_takes(graph):
    """Time dimensions go by `metric_time` in a query, so the graph's names for them aren't given."""
    with duckdb.connect(str(graph), read_only=True) as con:
        names = con.execute("SELECT name FROM nodes WHERE kind = 'dimension'").fetchall()
    matched = {
        entry["name"]
        for [name] in names
        for entry in get_context(name, graph)["matches"]
        if "__" in entry["name"]
    }
    time = {"revenue__event_date", "experiment_visitor__first_exposure_date"}

    assert matched == {name for [name] in names} - time
