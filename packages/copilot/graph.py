"""Build the knowledge graph, data/context.duckdb, from scratch (ADR-0008).

python -m copilot.graph <deployment folder>    (`make graph`)
"""

import os
import sys
from collections import Counter
from pathlib import Path

import duckdb
from evals.platform import Platform, PlatformError, find

from copilot.ingest import adr, dbt, glossary, relationships
from copilot.teams import team_names

GRAPH = Path(__file__).resolve().parents[2] / "data" / "context.duckdb"

SCHEMA = """
CREATE TABLE nodes (
    id VARCHAR PRIMARY KEY,
    source_type VARCHAR NOT NULL,
    kind VARCHAR NOT NULL,
    name VARCHAR NOT NULL,
    description VARCHAR,
    properties JSON NOT NULL
);
CREATE TABLE edges (
    src VARCHAR NOT NULL,
    dst VARCHAR NOT NULL,
    kind VARCHAR NOT NULL,
    source_type VARCHAR NOT NULL,
    properties JSON NOT NULL,
    UNIQUE (src, dst, kind)
);
"""


class GraphError(Exception):
    """The graph can't be built."""


def build(
    platform: Platform,
    path: Path = GRAPH,
    terms: Path | None = None,
    links: Path | None = None,
) -> tuple[Counter, Counter]:
    """Write the graph of `platform`, the glossary `terms` and the relationships `links` to `path`
    and return its node and edge counts by kind.

    It is written to a temporary file first, so a failed build leaves `path` as it was.
    """
    nodes, edges = dbt.ingest(platform.checkout, (*platform.tables, *platform.metric_tables))
    adr_nodes, adr_edges = adr.ingest(platform.checkout, nodes)
    nodes += adr_nodes
    edges |= adr_edges
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    temporary.unlink(missing_ok=True)
    try:
        with duckdb.connect(str(temporary)) as con:
            con.execute(SCHEMA)
            insert = "INSERT INTO nodes VALUES (?, ?, ?, ?, ?, ?)"
            con.executemany(insert, sorted(nodes))
            properties = {}
            # After the others, so that its readings' teams are checked against this graph's.
            if terms:
                more, properties = glossary.ingest(terms, nodes, team_names(con))
                con.executemany(insert, sorted(more))
                nodes, edges = nodes + more, edges | properties.keys()
            if links:
                properties |= relationships.ingest(links)
                edges |= properties.keys()
            ids = {node[0] for node in nodes}
            broken = [
                f"{src} {kind} {dst}: no node {end}"
                for src, dst, kind, _ in sorted(edges)
                for end in (src, dst)
                if end not in ids
            ]
            if broken:
                raise GraphError("Edges to nodes that don't exist:\n" + "\n".join(broken))
            con.executemany(
                "INSERT INTO edges VALUES (?, ?, ?, ?, ?)",
                [(*edge, properties.get(edge, "{}")) for edge in sorted(edges)],
            )
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)
    return Counter(node[2] for node in nodes), Counter(edge[2] for edge in edges)


def main(deployment: Path) -> None:
    try:
        nodes, edges = build(
            find(deployment),
            terms=deployment / "glossary.yaml",
            links=deployment / "relationships.yaml",
        )
    except (PlatformError, GraphError, ValueError) as error:
        sys.exit(str(error))
    print(GRAPH)
    for title, counts in (("nodes", nodes), ("edges", edges)):
        print(f"{title} ({counts.total()})")
        for kind, count in sorted(counts.items()):
            print(f"  {kind:<14}{count:>4}")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
