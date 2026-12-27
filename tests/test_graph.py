import json

import duckdb
import pytest
from copilot.graph import GraphError, build
from evals.platform import Platform


def shop(tmp_path, dimension, description=""):
    """A checkout with one table of one column, and a dimension that reads `dimension`."""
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


def test_a_long_decision_is_cut_at_a_paragraph_end(tmp_path):
    # 800 + 2 + 698 = 1,500 characters fit; the third paragraph doesn't.
    first, second = "a" * 800, "b" * 698
    record(tmp_path, "0001-a.md", f"## Decision\n\n{first}\n\n{second}\n\nc\n## Consequences\n")
    assert records(tmp_path)[0][0][2] == f"{first}\n\n{second}"


def test_naming_a_record_that_does_not_exist_fails_the_build(tmp_path):
    with pytest.raises(GraphError, match="table:core.sales explained_by adr:0002: no node"):
        records(tmp_path, "See ADR-0002.")
