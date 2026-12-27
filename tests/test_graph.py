import json

import duckdb
import pytest
from copilot.graph import GraphError, build
from evals.platform import Platform
from pydantic import ValidationError


def shop(tmp_path, dimension):
    """A checkout with one table of one column, and a dimension that reads `dimension`."""
    target = tmp_path / "checkout" / "dbt" / "target"
    target.mkdir(parents=True, exist_ok=True)
    model = {
        "resource_type": "model",
        "schema": "core",
        "alias": "sales",
        "description": "",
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
    (target / "manifest.json").write_text(json.dumps({"nodes": {"m": model}}))
    (target / "semantic_manifest.json").write_text(
        json.dumps({"semantic_models": [semantic_model], "metrics": []})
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
        ]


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
