"""Which metric can move which, from a deployment's relationships.yaml: a `moved_by` edge from a
metric to each one that can move it, with why and how long it takes (ADR-0040).
"""

import json
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict


class Relationship(BaseModel):
    model_config = ConfigDict(extra="forbid")

    metric: str
    moved_by: str
    why: str
    delay: str


def ingest(path: Path) -> dict[tuple, str]:
    """The edges of the file at `path`, with their properties. One that names an unknown metric has
    no node at that end, so it fails the build.
    """
    edges: dict[tuple, str] = {}
    for entry in yaml.safe_load(path.read_text()):
        link = Relationship.model_validate(entry)
        if link.metric == link.moved_by:
            raise ValueError(f"{link.metric} can't move itself, in {path}")
        edge = (f"metric:{link.metric}", f"metric:{link.moved_by}", "moved_by", "relationships")
        if edge in edges:
            raise ValueError(f"{link.metric} moved by {link.moved_by} is listed twice, in {path}")
        edges[edge] = json.dumps({"why": link.why, "delay": link.delay})
    return edges
