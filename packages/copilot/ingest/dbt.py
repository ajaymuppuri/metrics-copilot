"""The data layer of the graph: metrics, measures and dimensions from the checkout's
semantic_manifest.json (`metricflow`), tables, columns and teams from its manifest.json (`dbt`).
The teams are dbt's groups, and a metric's `meta.owner` names one (ADR-0015).

Only the tables Claude may read, directly or through a metric, get nodes (ADR-0005).
"""

import json
from collections.abc import Sequence
from pathlib import Path


def ingest(checkout: Path, tables: Sequence[str]) -> tuple[list[tuple], set[tuple]]:
    """Nodes (id, source_type, kind, name, description, properties) and edges
    (src, dst, kind, source_type) of the dbt project in `checkout`.
    """
    target = checkout / "dbt" / "target"
    manifest = json.loads((target / "manifest.json").read_text())
    semantic = json.loads((target / "semantic_manifest.json").read_text())
    nodes: list[tuple] = []
    edges: set[tuple] = set()

    def node(source_type, kind, name, description=None, key=None, **properties):
        properties = {k: v for k, v in properties.items() if v}
        description = (description or "").strip() or None
        nodes.append(
            (f"{kind}:{key or name}", source_type, kind, name, description, json.dumps(properties))
        )

    def edge(src, kind, dst, source_type="metricflow"):
        edges.add((src, dst, kind, source_type))

    if not manifest.get("groups"):
        raise ValueError("The manifest has no groups, so there are no teams to own the metrics.")
    for group in manifest["groups"].values():
        node("dbt", "team", group["name"], group.get("description"))

    measures = {}  # measure name (unique in MetricFlow) -> its node id
    dimensions = {}  # measure name -> the dimension ids of its semantic model
    for model in semantic["semantic_models"]:
        relation = model["node_relation"]
        table = f"{relation['schema_name']}.{relation['alias']}"
        entity = model["primary_entity"] or next(
            e["name"] for e in model["entities"] if e["type"] == "primary"
        )
        own = set()
        for d in model["dimensions"]:
            name = f"{entity}__{d['name']}"
            node("metricflow", "dimension", name, d["description"], type=d["type"])
            edge(f"dimension:{name}", "reads_column", f"column:{table}.{d['expr'] or d['name']}")
            own.add(f"dimension:{name}")
        for m in model["measures"]:
            key = f"{model['name']}.{m['name']}"
            node(
                "metricflow",
                "measure",
                m["name"],
                m["description"],
                key,
                agg=m["agg"],
                expr=m["expr"],
                adds_up=not m.get("non_additive_dimension"),
            )
            edge(f"measure:{key}", "reads_table", f"table:{table}")
            measures[m["name"]] = f"measure:{key}"
            dimensions[m["name"]] = own

    for metric in semantic["metrics"]:
        name, params = metric["name"], metric["type_params"]
        source = f"metric:{name}"
        node(
            "metricflow",
            "metric",
            name,
            metric["description"],
            type=metric["type"],
            label=metric["label"],
            expr=params["expr"],
            unshifted=not any(
                m.get("offset_window") or m.get("offset_to_grain") for m in params["metrics"] or []
            ),
            filter=metric["filter"],
            meta=metric["config"]["meta"],
        )
        # A missing or unknown owner has no team node, so the build fails on this edge.
        edge(source, "owned_by", f"team:{metric['config']['meta'].get('owner')}")
        inputs = [params["numerator"], params["denominator"], *(params["metrics"] or [])]
        for other in filter(None, inputs):
            edge(source, "uses_metric", f"metric:{other['name']}")
        if params["measure"]:
            edge(source, "uses_measure", measures[params["measure"]["name"]])
        # What every measure behind the metric can be grouped by (input_measures is transitive).
        shared = [dimensions[m["name"]] for m in params["input_measures"]]
        for dimension in set.intersection(*shared) if shared else ():
            edge(source, "has_dimension", dimension)

    models = {
        unique_id: (f"{model['schema']}.{model['alias']}", model)
        for unique_id, model in manifest["nodes"].items()
        if model["resource_type"] == "model" and f"{model['schema']}.{model['alias']}" in tables
    }
    for table, model in models.values():
        node("dbt", "table", table, model["description"])
        for column in model["columns"].values():
            key = f"{table}.{column['name']}"
            node("dbt", "column", column["name"], column["description"], key)
            edge(f"table:{table}", "has_column", f"column:{key}", "dbt")
        for upstream in model["depends_on"]["nodes"]:
            if upstream in models:
                edge(f"table:{table}", "reads_table", f"table:{models[upstream][0]}", "dbt")

    return nodes, edges
