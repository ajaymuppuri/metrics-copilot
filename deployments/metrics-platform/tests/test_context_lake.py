"""`get_context` on the graph of the connected metrics-platform checkout."""

import json
from pathlib import Path

import duckdb
import pytest
from copilot import server as copilot
from copilot.context import PIECES, get_context, pieces
from copilot.graph import build
from evals.platform import find

pytestmark = pytest.mark.filterwarnings("ignore:.*not the pinned:UserWarning")
DEPLOYMENT = Path(__file__).resolve().parents[1]
METRICS = 18


@pytest.fixture(scope="module")
def graph(tmp_path_factory):
    path = tmp_path_factory.mktemp("graph") / "context.duckdb"
    build(find(DEPLOYMENT), path, DEPLOYMENT / "glossary.yaml", DEPLOYMENT / "relationships.yaml")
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


def movers(question, graph, team=None):
    found = get_context(question, graph, team).get("moved_by", {})
    return {metric: {link["metric"] for link in links} for metric, links in found.items()}


def test_a_metric_comes_with_what_can_move_it(graph):
    question = "Why did Acme Europe's one-off purchases fall?"
    [link] = get_context(question, graph)["moved_by"]["purchases_revenue"]
    assert link["metric"] == "product_clicks"
    assert link["why"] and link["delay"] == "same day"
    same = ("country_code", "org_id", "org_name", "plan_tier", "region")
    assert link["breakdowns_there"] == {f"revenue__{n}": f"product_event__{n}" for n in same}

    # Both read one table, so the names are the same.
    [link] = get_context("Why did product clicks fall?", graph)["moved_by"]["product_clicks"]
    assert link["metric"] == "product_page_views" and "breakdowns_there" not in link


def test_a_term_comes_with_what_can_move_its_readings(graph):
    [(metric, parts)] = movers("Why did our revenue drop?", graph).items()
    assert metric == "net_revenue" and len(parts) == 6
    assert movers("Why did our revenue drop?", graph, "finance") == {metric: parts}
    assert movers("Why did our revenue drop?", graph, "sales") == {}  # gross billed revenue


def test_a_question_gets_nothing_else_from_the_relationships(graph, tmp_path):
    without = tmp_path / "context.duckdb"
    build(find(DEPLOYMENT), without, DEPLOYMENT / "glossary.yaml")
    for question in ("What was net revenue?", "What was our revenue?", "refunds by region", "MRR"):
        found = get_context(question, graph)
        found.pop("moved_by", None)
        assert found == get_context(question, without)
    assert "moved_by" not in get_context("What is the chargeback rate?", graph)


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


def revenue(graph, team, question="What was our revenue?"):
    """The glossary entry of "revenue" for a user of `team`."""
    [term] = get_context(question, graph, team)["glossary"]
    assert {r["points_to"] for r in term["readings"]} == {"net_revenue", "gross_billed_revenue"}
    return term


@pytest.mark.parametrize(
    ("team", "metric", "name"),
    [("finance", "net_revenue", "Finance"), ("sales", "gross_billed_revenue", "Sales")],
)
def test_a_team_with_a_reading_gets_its_own(graph, team, metric, name):
    term = revenue(graph, team)

    assert term["use"] == metric
    assert term["ask_back"] is False
    assert "why" not in term
    assert term["assumption"] == (
        f"Using {name}'s definition of revenue, {metric}, because you're in {name}."
    )
    assert {r["points_to"]: r["teams"] for r in term["readings"]} == {
        "net_revenue": ["finance"],
        "gross_billed_revenue": ["sales"],
    }


@pytest.mark.parametrize("team", ["product", "growth", None])
def test_without_a_reading_for_the_team_it_is_asked(graph, team):
    result = get_context("What was our revenue?", graph, team)

    assert result == get_context("What was our revenue?", graph)
    [term] = result["glossary"]
    assert term["ask_back"] is True
    assert term["why"]
    assert "use" not in term


@pytest.mark.parametrize(
    ("team", "question", "named", "ask_back"),
    [
        ("finance", "What would Sales report as revenue?", ["sales"], False),
        ("finance", "What would Product call revenue?", ["product"], True),
        ("finance", "Would Sales and Product agree on revenue?", ["product", "sales"], True),
        ("finance", "How did the sales team do on revenue?", ["sales"], False),
        ("product", "What would Sales report as revenue?", ["sales"], False),
    ],
)
def test_another_team_named_leaves_the_reading_open(graph, team, question, named, ask_back):
    term = revenue(graph, team, question)

    assert term["named_teams"] == named
    assert term["ask_back"] is ask_back
    # `why` says why to ask, so it goes when the question back does.
    assert ("why" in term) is ask_back
    assert "use" not in term and "assumption" not in term
    assert all("teams" in reading for reading in term["readings"])


NET, GROSS = "net_revenue", "gross_billed_revenue"
TEAMS = ("finance", "sales", "growth", "product", None)
ASKED = (None, True, None, None)
# By question, for each of TEAMS: use, ask_back, named_teams and if_ordinary_word's use.
TABLE = {
    "What was our revenue growth?": [
        (None, True, ["growth"], NET),
        (None, True, ["growth"], GROSS),
        ASKED,
        (None, True, ["growth"], None),
        ASKED,
    ],
    "What was revenue by product?": [
        (None, True, ["product"], NET),
        (None, True, ["product"], GROSS),
        (None, True, ["product"], None),
        ASKED,
        ASKED,
    ],
    "What were our sales in November?": [
        (NET, False, None, None),
        (GROSS, False, None, None),
        ASKED,
        ASKED,
        ASKED,
    ],
    "What were our sales in November compared with sales in October?": [
        (NET, False, None, None),
        (GROSS, False, None, None),
        ASKED,
        ASKED,
        ASKED,
    ],
    "What would Sales report as revenue?": [
        (None, False, ["sales"], NET),
        (GROSS, False, None, None),
        (None, False, ["sales"], None),
        (None, False, ["sales"], None),
        ASKED,
    ],
    # The team's words are no term: there is nothing to resolve.
    "How did the sales team do on refunds?": [None] * 5,
}


@pytest.mark.parametrize(
    ("question", "team", "expected"),
    [(q, team, row) for q, rows in TABLE.items() for team, row in zip(TEAMS, rows, strict=True)],
)
def test_what_each_team_gets(graph, question, team, expected):
    result = get_context(question, graph, team)

    assert "team:" not in json.dumps(result)
    if expected is None:
        assert ids(result["matches"]) == ["metric:refunds"]
        assert "glossary" not in result
        return
    [term] = result["glossary"]
    ordinary = term.get("if_ordinary_word", {})
    got = (term.get("use"), term["ask_back"], term.get("named_teams"), ordinary.get("use"))
    assert got == expected
    assert ("assumption" in term) is ("use" in term)
    if ordinary:
        name = team.title()
        assert ordinary["assumption"] == (
            f"Using {name}'s definition of revenue, {ordinary['use']}, because you're in {name}."
        )


def test_a_team_named_beside_its_word_for_the_term_counts(graph):
    term = revenue(graph, "finance", "How did the sales team do on sales?")

    assert term["named_teams"] == ["sales"]


def test_a_teams_name_that_alone_gave_the_term_is_not_named_however_often(graph):
    term = revenue(graph, "finance", "How do Sales count sales?")

    assert term["use"] == "net_revenue"
    assert "named_teams" not in term


def test_a_metric_named_wins_over_the_team(graph):
    result = get_context("What was net revenue?", graph, "sales")

    assert ids(result["matches"]) == ["metric:net_revenue"]
    assert "glossary" not in result
    assert result == get_context("What was net revenue?", graph)


def test_teams_change_no_term_without_team_readings(graph):
    question = "How many conversions did Sales get?"
    result = get_context(question, graph, "finance")

    [conversion] = [term for term in result["glossary"] if term["term"] == "conversion"]
    assert conversion in get_context(question, graph)["glossary"]
    assert conversion["ask_back"] is False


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
        ("What was our net revenue churn?", "net revenue churn"),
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

    assert ids(result["matches"]) == [
        "dimension:product_event__plan_tier",
        "dimension:revenue__plan_tier",
        "dimension:subscription_day__plan_tier",
    ]
    assert len(result["certified_metrics"]) == METRICS
    assert result["message"]


def test_a_dimension_comes_with_its_columns_description(graph):
    columns = get_context("What is churn by plan tier?", graph)["related"]

    assert ids(columns) == [
        "column:core_metrics.product_events.plan_tier",
        "column:core_metrics.daily_revenue.plan_tier",
        "column:core_metrics.subscription_days.plan_tier",
    ]
    assert all("active on event_date" in column["description"] for column in columns[:2])


@pytest.mark.parametrize(
    ("question", "names"),
    [
        ("What were refunds by region?", ["revenue__region"]),
        ("What was our revenue by region?", ["revenue__region"]),
        ("How many clicks by region?", ["product_event__region"]),
        ("Clicks and refunds by region", ["product_event__region", "revenue__region"]),
        # A breakdown it doesn't have stays, so that Claude can say so.
        ("Refunds by region and page", ["product_event__page", "revenue__region"]),
        ("Refunds by region and variant", ["experiment_visitor__variant", "revenue__region"]),
        # The metric doesn't have it, so all that do are given.
        (
            "Experiment visitors by region",
            ["product_event__region", "revenue__region", "subscription_day__region"],
        ),
    ],
)
def test_a_breakdown_is_that_of_the_named_metric(graph, question, names):
    found = [m["name"] for m in get_context(question, graph)["matches"]]
    assert sorted(name for name in found if "__" in name) == names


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
    time = {
        "revenue__event_date",
        "experiment_visitor__first_exposure_date",
        "product_event__event_date",
        "subscription_day__event_date",
    }

    assert matched == {name for [name] in names} - time


@pytest.mark.parametrize(
    ("team", "use"), [("finance", "net_revenue"), ("sales", "gross_billed_revenue"), (None, None)]
)
def test_an_uncertified_metric_beside_a_teams_term(graph, team, use):
    both = get_context("What was our revenue and our MRR?", graph, team)
    own = get_context("What is the sales team's MRR?", graph, team)

    assert both["not_certified"] == own["not_certified"] == ["monthly recurring revenue"]
    assert both["glossary"][0].get("use") == use
    assert own["matches"] == []
    assert "glossary" not in own


# Few enough nodes to stay under the limit, so that a piece left out makes no room for others.
ASKED = "What were clicks by region, and MRR in November? And the chargeback rate?"


@pytest.mark.parametrize("piece", ["adr", "columns", "dimensions", "measures"])
def test_a_piece_left_out_takes_only_its_own_nodes_away(graph, piece):
    kind = PIECES[piece]
    # A breakdown's column comes with the breakdown.
    gone = ("dimension:", "column:") if piece == "dimensions" else (f"{kind}:",)
    whole, less = get_context(ASKED, graph), get_context(ASKED, graph, off=[piece])
    for part in ("matches", "related"):
        kept = [id for id in ids(whole[part]) if not id.startswith(gone)]
        assert ids(less[part]) == kept
    assert f"{kind}:" in " ".join(ids(whole["matches"]) + ids(whole["related"]))
    assert less.get("moved_by") == whole["moved_by"]
    assert less.get("glossary") == whole.get("glossary")
    assert less["not_certified"] == whole["not_certified"]


def test_the_other_pieces_left_out(graph):
    whole = get_context(ASKED, graph)
    without = {piece: get_context(ASKED, graph, off=[piece]) for piece in PIECES}
    assert without["movers"] == {k: v for k, v in whole.items() if k != "moved_by"}
    assert "not_certified" not in without["uncertified"]
    term = "What was our revenue?"
    assert "glossary" in get_context(term, graph)
    assert "glossary" not in get_context(term, graph, off=["glossary"])


def test_every_question_can_be_asked_without_any_piece(graph):
    for team in (None, "sales"):
        for name in get_context("", graph)["certified_metrics"]:
            get_context(f"{name} by region for revenue", graph, team, tuple(PIECES))


def test_an_unknown_piece_is_an_error():
    assert pieces(" columns,adr,adr") == ("adr", "columns") and pieces("") == ()
    with pytest.raises(ValueError, match="No such piece of context: joy"):
        pieces("adr,joy")
