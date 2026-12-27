import json

import duckdb
import pytest
from copilot.graph import GraphError, build
from evals.platform import Platform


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
