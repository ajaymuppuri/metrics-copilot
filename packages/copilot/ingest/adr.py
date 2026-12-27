"""The decision records of the graph: a node per file in the checkout's docs/adr/, and an
`explained_by` edge to it from each metric, measure or table whose description names it.
"""

import json
import re
from pathlib import Path


def ingest(checkout: Path, described: list[tuple]) -> tuple[list[tuple], set[tuple]]:
    """Nodes (id, source_type, kind, name, description, properties) of the records, and edges
    (src, dst, kind, source_type) to them from the `described` nodes.
    """
    nodes: list[tuple] = []
    for path in (checkout / "docs" / "adr").glob("[0-9]*.md"):
        text = path.read_text(encoding="utf-8")
        title = re.search(r"^# (.+)$", text, re.MULTILINE)
        status = re.search(r"^Status: (.+)$", text, re.MULTILINE)
        properties = {"path": path.relative_to(checkout).as_posix()}
        if status:
            properties["status"] = status[1]
        number = path.name.split("-")[0]
        nodes.append(
            (
                f"adr:{number}",
                "adr",
                "adr",
                title[1] if title else path.stem,
                decision(text),
                json.dumps(properties),
            )
        )

    edges = {
        (node_id, f"adr:{number}", "explained_by", "adr")
        for node_id, _, kind, _, description, _ in described
        if kind in ("metric", "measure", "table")
        for number in re.findall(r"ADR-(\d{4})", description or "")
    }
    return nodes, edges


def decision(text: str) -> str | None:
    """The whole "Decision" section of a record. What Claude gets of it is up to the reader."""
    section = re.search(r"^## Decision$(.*?)(?=^## |\Z)", text, re.MULTILINE | re.DOTALL)
    return (section[1].strip() if section else "") or None
