"""The business terms of a deployment's glossary.yaml: a `term` node each (`glossary`), with a
`can_mean` edge to each metric or dimension a reading points to. The edge holds the teams that use
the term that way (ADR-0015). Also an `uncertified` node for each metric it names as not certified.
"""

import json
import re
from collections.abc import Collection
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator


def words(text: str) -> list[str]:
    """What a text is compared by."""
    return re.findall(r"\w+", text.lower())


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


class Uncertified(BaseModel):
    """A metric people ask for that the platform doesn't certify."""

    model_config = ConfigDict(extra="forbid")

    uncertified: str
    also: list[str] = []


def ingest(
    path: Path, graph: list[tuple], teams: Collection[str]
) -> tuple[list[tuple], dict[tuple, str]]:
    """Nodes of the glossary at `path`, and its edges with their properties.
    `graph` holds the graph's other nodes: a reading's name that is neither a metric nor a dimension among them is
    left as it is, so the edge fails the build. An uncertified metric must not go by a certified
    one's name, label or synonym. `teams` are the graph's teams, the only ones a reading may list.
    """
    ids = {node[0] for node in graph}
    certified = {}
    for _, _, kind, name, _, properties in graph:
        if kind == "metric":
            held = json.loads(properties)
            synonyms = held.get("meta", {}).get("synonyms", [])
            for text in (name, held.get("label") or name, *synonyms):
                certified[tuple(words(text))] = name
    nodes: list[tuple] = []
    edges: dict[tuple, str] = {}
    for entry in yaml.safe_load(path.read_text()):
        if "uncertified" in entry:
            metric = Uncertified.model_validate(entry)
            for text in (metric.uncertified, *metric.also):
                if name := certified.get(tuple(words(text))):
                    raise ValueError(f"{text!r} is listed as uncertified but names metric {name}")
            properties = json.dumps({"also": metric.also})
            node_id = f"uncertified:{metric.uncertified}"
            nodes.append((node_id, "glossary", "uncertified", metric.uncertified, None, properties))
            continue
        term = Term.model_validate(entry)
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
