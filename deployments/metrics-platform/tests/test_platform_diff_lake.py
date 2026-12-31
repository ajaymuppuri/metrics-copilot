"""What `make platform-diff` reads from the connected platform: its manifests and its lake."""

import json
from pathlib import Path

from evals.platform import find
from evals.platform_diff import definitions, describe, lake_columns


def test_reads_every_column_and_definition_of_the_platform():
    platform = find(Path(__file__).resolve().parents[1])
    target = platform.checkout / "dbt" / "target"
    columns = lake_columns(platform)
    tables = (*platform.tables, *platform.metric_tables)

    assert {column.rsplit(".", 1)[0] for column in columns} == set(tables)
    # Every documented column, and any that dbt's manifest leaves out.
    nodes = json.loads((target / "manifest.json").read_text())["nodes"].values()
    documented = {
        f"{node['schema']}.{node['alias']}.{column}"
        for node in nodes
        if node["resource_type"] == "model" and f"{node['schema']}.{node['alias']}" in tables
        for column in node["columns"]
    }
    assert documented <= columns

    found = definitions(target, columns)
    assert found.metrics and found.dimensions and found.teams
    assert all(any(f.startswith("measures.") for f in fields) for fields in found.metrics.values())
    assert describe(found, definitions(target, columns), []) == []
