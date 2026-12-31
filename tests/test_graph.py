import json

import duckdb
import pytest
from copilot.graph import GraphError, build
from evals.platform import Platform
from pydantic import ValidationError


def shop(tmp_path, dimension, description="", owner=None, teams=("shopkeepers",)):
    """A checkout with one table of one column, a dimension that reads `dimension`, `teams` as
    dbt groups and, with an `owner`, a metric that names it.
    """
    target = tmp_path / "checkout" / "dbt" / "target"
    target.mkdir(parents=True, exist_ok=True)
    model = {
        "resource_type": "model",
        "schema": "core",
        "alias": "sales",
        "description": description,
        "columns": {"country": {"name": "country", "description": ""}},
        "depends_on": {"nodes": []},
    }
    semantic_model = {
        "name": "sales",
        "node_relation": {"schema_name": "core", "alias": "sales"},
        "primary_entity": "sale",
        "entities": [],
        "dimensions": [
            {"name": dimension, "description": None, "type": "categorical", "expr": None}
        ],
        "measures": [],
    }
    groups = {team: {"name": team} for team in teams}
    params = dict.fromkeys(["expr", "numerator", "denominator", "metrics", "measure"])
    metric = {
        "name": "takings",
        "description": None,
        "type": "simple",
        "label": None,
        "filter": None,
        "config": {"meta": {"owner": owner}},
        "type_params": params | {"input_measures": []},
    }
    (target / "manifest.json").write_text(json.dumps({"nodes": {"m": model}, "groups": groups}))
    (target / "semantic_manifest.json").write_text(
        json.dumps({"semantic_models": [semantic_model], "metrics": [metric] if owner else []})
    )
    return Platform(tmp_path / "checkout", "abc", tmp_path, tmp_path, ("core.sales",))


def test_a_broken_edge_fails_the_build_and_leaves_the_last_graph(tmp_path):
    path = tmp_path / "out" / "context.duckdb"
    build(shop(tmp_path, "country"), path)
    with pytest.raises(GraphError, match="no node column:core.sales.colour"):
        build(shop(tmp_path, "colour"), path)
    assert [file.name for file in path.parent.iterdir()] == ["context.duckdb"]
    with duckdb.connect(str(path), read_only=True) as con:
        assert con.execute("SELECT id, description FROM nodes ORDER BY id").fetchall() == [
            ("column:core.sales.country", None),
            ("dimension:sale__country", None),
            ("table:core.sales", None),
            ("team:shopkeepers", None),
        ]


def test_an_owner_that_is_not_a_team_fails_the_build(tmp_path):
    broken = "metric:takings owned_by team:nobody: no node team:nobody"
    with pytest.raises(GraphError, match=broken):
        build(shop(tmp_path, "country", owner="nobody"), tmp_path / "context.duckdb")


def test_a_manifest_without_groups_fails_the_build(tmp_path):
    with pytest.raises(ValueError, match="no groups"):
        build(shop(tmp_path, "country", teams=()), tmp_path / "context.duckdb")


def glossary(tmp_path, first, second):
    """A glossary with one term, whose two readings are `first` and `second`."""
    path = tmp_path / "glossary.yaml"
    path.write_text(
        "- term: place\n  ask_back: false\n  why: Say which.\n  readings:\n"
        f"    - {{meaning: one, {first}}}\n    - {{meaning: other, {second}}}\n"
    )
    return path


def test_a_term_that_points_to_an_unknown_name_fails_the_build(tmp_path):
    terms = glossary(tmp_path, "points_to: sale__country", "points_to: sale__colour")
    with pytest.raises(GraphError, match="term:place can_mean sale__colour: no node sale__colour"):
        build(shop(tmp_path, "country"), tmp_path / "context.duckdb", terms)


def test_two_defaults_on_one_term_fail_the_build(tmp_path):
    reading = "points_to: sale__country, default: true"
    terms = glossary(tmp_path, reading, reading)
    with pytest.raises(ValidationError, match="more than one reading is the default"):
        build(shop(tmp_path, "country"), tmp_path / "context.duckdb", terms)


@pytest.mark.parametrize(
    ("first", "second", "error"),
    [
        ("shopkeepers", "pirates", "term:place: not a team: pirates"),
        ("shopkeepers", "shopkeepers", "a team is on more than one reading"),
    ],
)
def test_a_wrong_team_in_the_glossary_fails_the_build(tmp_path, first, second, error):
    terms = glossary(
        tmp_path,
        f"points_to: sale__country, teams: [{first}]",
        f"points_to: takings, teams: [{second}]",
    )
    platform = shop(tmp_path, "country", owner="shopkeepers")
    with pytest.raises(ValueError, match=error):
        build(platform, tmp_path / "context.duckdb", terms)
    assert not list(tmp_path.glob("context.duckdb*"))


@pytest.mark.parametrize("wording", ["total_sales", "Sales total", "Turnover"])
def test_an_uncertified_name_that_a_metric_has_fails_the_build(tmp_path, wording):
    platform = shop(tmp_path, "country")
    metric = {
        "name": "total_sales",
        "label": "Sales total",
        "description": None,
        "type": "derived",
        "type_params": dict.fromkeys(["expr", "numerator", "denominator", "metrics", "measure"])
        | {"input_measures": []},
        "filter": None,
        "config": {"meta": {"synonyms": ["turnover"]}},
    }
    path = platform.checkout / "dbt" / "target" / "semantic_manifest.json"
    manifest = json.loads(path.read_text()) | {"metrics": [metric]}
    path.write_text(json.dumps(manifest))
    terms = tmp_path / "glossary.yaml"
    terms.write_text(f"- uncertified: recurring sales\n  also: [{wording}]\n")
    with pytest.raises(ValueError, match="names metric total_sales"):
        build(platform, tmp_path / "context.duckdb", terms)


def links(tmp_path, *entries):
    path = tmp_path / "relationships.yaml"
    path.write_text("".join(f"- {{{entry}, why: so, delay: same day}}\n" for entry in entries))
    return path


@pytest.mark.parametrize(
    ("entries", "error"),
    [
        (["metric: takings, moved_by: visits"], "metric:takings moved_by metric:visits: no node"),
        (["metric: visits, moved_by: takings"], "metric:visits moved_by metric:takings: no node"),
        (["metric: takings, moved_by: takings"], "takings can't move itself"),
        (["metric: takings, moved_by: visits"] * 2, "takings moved by visits is listed twice"),
        (["metric: takings, moved_by: visits, since: today"], "Extra inputs are not permitted"),
    ],
)
def test_a_wrong_relationship_fails_the_build(tmp_path, entries, error):
    platform = shop(tmp_path, "country", owner="shopkeepers")
    with pytest.raises((GraphError, ValueError), match=error):
        build(platform, tmp_path / "context.duckdb", links=links(tmp_path, *entries))
    assert not list(tmp_path.glob("context.duckdb*"))


def record(tmp_path, name, text):
    folder = tmp_path / "checkout" / "docs" / "adr"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_text(text)


def records(tmp_path, description=""):
    """The ADR nodes and `explained_by` edges of a shop whose table has `description`."""
    path = tmp_path / "context.duckdb"
    build(shop(tmp_path, "country", description), path)
    with duckdb.connect(str(path), read_only=True) as con:
        return (
            con.execute(
                "SELECT id, name, description, properties::VARCHAR FROM nodes "
                "WHERE source_type = 'adr' ORDER BY id"
            ).fetchall(),
            con.execute("SELECT src, dst FROM edges WHERE kind = 'explained_by'").fetchall(),
        )


def test_a_record_without_a_decision_is_a_node_without_a_description(tmp_path):
    record(tmp_path, "0001-a.md", "# ADR-0001: A\n\nStatus: Accepted\n\n## Context\nText.\n")
    nodes, edges = records(tmp_path, "Sales, not orders (ADR-0001).")
    properties = '{"path": "docs/adr/0001-a.md", "status": "Accepted"}'
    assert nodes == [("adr:0001", "ADR-0001: A", None, properties)]
    assert edges == [("table:core.sales", "adr:0001")]


def test_only_the_decision_section_is_kept(tmp_path):
    record(tmp_path, "0001-a.md", "## Context\nx\n## Decision\n\na\n\nb\n## Consequences\ny\n")
    assert records(tmp_path)[0][0][2] == "a\n\nb"


def test_naming_a_record_that_does_not_exist_fails_the_build(tmp_path):
    with pytest.raises(GraphError, match="table:core.sales explained_by adr:0002: no node"):
        records(tmp_path, "See ADR-0002.")
