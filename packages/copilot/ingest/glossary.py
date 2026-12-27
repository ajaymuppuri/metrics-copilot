"""The business terms of a deployment's glossary.yaml: a `term` node each (`glossary`), with a
`can_mean` edge to each metric or dimension a reading points to. The edge holds the teams that use
the term that way (ADR-0015).
"""

import json
from collections.abc import Collection
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator


class Reading(BaseModel):
    model_config = ConfigDict(extra="forbid")

    meaning: str
    points_to: str  # a metric's or dimension's name
    default: bool = False
    teams: list[str] = []


class Term(BaseModel):
    model_config = ConfigDict(extra="forbid")

    term: str
    also: list[str] = []
    readings: list[Reading] = Field(min_length=2)
    ask_back: bool
    why: str

    @field_validator("readings")
    @classmethod
    def one_default(cls, readings: list[Reading]) -> list[Reading]:
        if sum(reading.default for reading in readings) > 1:
            raise ValueError("more than one reading is the default")
        teams = [team for reading in readings for team in reading.teams]
        if len(set(teams)) < len(teams):
            raise ValueError("a team is on more than one reading")
        return readings


def ingest(
    path: Path, ids: Collection[str], teams: Collection[str]
) -> tuple[list[tuple], dict[tuple, str]]:
    """Nodes of the glossary at `path`, and its edges with their properties. `ids` are the graph's
    other nodes: a name that is neither a metric nor a dimension among them is left as it is, so
    the edge fails the build. `teams` are the graph's teams, the only ones a reading may list.
    """
    nodes: list[tuple] = []
    edges: dict[tuple, str] = {}
    for term in map(Term.model_validate, yaml.safe_load(path.read_text())):
        source = f"term:{term.term}"
        properties = term.model_dump(
            include={"also", "readings", "ask_back"}, exclude={"readings": {"__all__": {"teams"}}}
        )
        nodes.append(
            (source, "glossary", "term", term.term, term.why.strip(), json.dumps(properties))
        )
        for reading in term.readings:
            name = reading.points_to
            found = (i for i in (f"metric:{name}", f"dimension:{name}") if i in ids)
            if unknown := [team for team in reading.teams if team not in teams]:
                raise ValueError(f"{source}: not a team: {', '.join(unknown)}, in {path}")
            edge = (source, next(found, name), "can_mean", "glossary")
            edges[edge] = json.dumps({"teams": reading.teams})
    return nodes, edges
