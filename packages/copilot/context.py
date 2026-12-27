"""What the server reads from the knowledge graph: the part one question needs (`get_context`),
matched as text, and the certified metrics with the tables behind them.
"""

import json
import re
from pathlib import Path

import duckdb

from copilot.graph import GRAPH
from copilot.ingest.glossary import words as _words

MATCHES = 5
NODES = 20  # matches and related together
NO_MATCH = (
    "The question names no metric or glossary term as this server knows them. "
    "If a word in it means the same as one of `terms`, call get_context again with the same question, using that term in place of the word. "
    "`certified_metrics` lists every metric there is: use one if it fits. If none does, no "
    "certified metric covers the question: say so, and don't calculate one."
)
NOT_CERTIFIED = (
    "`not_certified` holds the metrics the question names that are not certified. Tell the user "
    "that each one isn't a certified metric. Don't calculate it, and don't use another metric as "
    "if it were the same. Answer the rest of the question as usual."
)


class ContextError(Exception):
    """There is no graph to read."""


def _find(words: list[str], phrase: list[str]) -> list[range]:
    """Where `phrase` is in `words`, as whole words."""
    size = len(phrase)
    starts = range(len(words) - size + 1)
    return [range(i, i + size) for i in starts if words[i : i + size] == phrase]


def _phrases(node_id: str, kind: str, name: str, properties: dict) -> list[tuple[int, str]]:
    """What a question can call a node, each with its rank: 0 for a name, synonym or term."""
    if kind == "metric":
        synonyms = properties.get("meta", {}).get("synonyms", [])
        return [(0, name), *((0, s) for s in synonyms), (1, properties.get("label") or name)]
    if kind in ("term", "uncertified"):
        return [(0, name), *((1, other) for other in properties.get("also", []))]
    # A time dimension stays out: a query takes `metric_time` for it, not the graph's name.
    if kind == "dimension" and properties.get("type") != "time":
        return [(0, name), (1, name.split("__")[-1].replace("_", " "))]
    return []


def _matches(question: str, nodes: dict) -> list[str]:
    """The ids the question names, best first. A longer phrase takes its words, so that "net
    revenue" doesn't also give the term "revenue".
    """
    phrases = sorted(
        (-len(_words(text)), rank, node_id, _words(text))
        for node_id, (kind, name, _, properties) in nodes.items()
        for rank, text in _phrases(node_id, kind, name, properties)
    )
    words = _words(question)
    taken: set[range] = set()  # where a phrase was found
    found: dict[str, tuple[int, int]] = {}
    for length, rank, node_id, phrase in phrases:
        for place in _find(words, phrase):
            # The same words give every node that goes by them; part of them gives none.
            if not any(other != place and set(other) & set(place) for other in taken):
                taken.add(place)
                found[node_id] = min(found.get(node_id, (rank, length)), (rank, length))
    return sorted(found, key=lambda node_id: (found[node_id], node_id))


def _neighbours(node_id: str, edges: dict) -> list[str]:
    """A term's readings, or a metric's decision records, tables, inputs and measure."""

    return [
        *_to(edges, node_id, "explained_by"),
        *_tables(node_id, edges),
        *_to(edges, node_id, "uses_metric", "uses_measure", "can_mean"),
    ]


def _to(edges: dict, src: str, *kinds: str) -> list[str]:
    return [dst for kind in kinds for dst in edges.get((src, kind), [])]


def _tables(node_id: str, edges: dict) -> list[str]:
    """The ids of the tables behind a metric."""
    parts = [node_id]
    for part in parts:  # grows: the metrics and measures it is made of
        parts += _to(edges, part, "uses_metric", "uses_measure")
    return [table for part in parts for table in _to(edges, part, "reads_table")]


def _excerpt(record: str, names: list[str]) -> str:
    """The paragraphs and list items of a decision record that mention one of `names`. A whole
    record is thousands of characters (ADR-0027).
    """
    blocks = re.split(r"\n(?=\s*\n|\s*[-*] |#|\|)", record)
    phrases = [_words(name) for name in names]
    return "\n".join(b.strip() for b in blocks if any(_find(_words(b), p) for p in phrases))


def _load(path: Path | None) -> tuple[dict, dict]:
    """The graph's nodes by id, and the ids its edges lead to by (source, kind)."""
    path = path or GRAPH
    if not path.exists():
        raise ContextError(f"There is no knowledge graph at {path}.")
    with duckdb.connect(str(path), read_only=True) as con:
        nodes = {
            node_id: (kind, name, description, json.loads(properties))
            for node_id, kind, name, description, properties in con.execute(
                "SELECT id, kind, name, description, properties FROM nodes ORDER BY id"
            ).fetchall()
        }
        edges: dict[tuple[str, str], list[str]] = {}
        for src, kind, dst in con.execute(
            "SELECT src, kind, dst FROM edges ORDER BY ALL"
        ).fetchall():
            edges.setdefault((src, kind), []).append(dst)
    return nodes, edges


def certified_metrics(path: Path | None = None) -> dict[str, dict]:
    """By name, each certified metric's other names (`names`), the tables behind it and the names
    of its dimensions without their entity.
    """
    nodes, edges = _load(path)
    return {
        name: {
            "names": [text for _, text in _phrases(node_id, kind, name, properties)],
            "tables": sorted({nodes[t][1] for t in _tables(node_id, edges)}),
            "dimensions": {
                nodes[d][1].split("__")[-1] for d in _to(edges, node_id, "has_dimension")
            },
        }
        for node_id, (kind, name, _, properties) in nodes.items()
        if kind == "metric" and properties.get("meta", {}).get("certified")
    }


def get_context(question: str, path: Path | None = None) -> dict:
    nodes, edges = _load(path)

    named = _matches(question, nodes)
    # A question that also names one of a term's readings has said which it means.
    named = [n for n in named if not set(edges.get((n, "can_mean"), [])) & set(named)]
    # An uncertified metric only takes its words, and is told apart from what did match.
    not_certified = [nodes[n][1] for n in named if nodes[n][0] == "uncertified"]
    named = [n for n in named if nodes[n][0] != "uncertified"]
    # "Churn by region" names a dimension, but still no metric.
    uncovered = {}
    if not any(nodes[node_id][0] in ("metric", "term") for node_id in named):
        metrics = [name for kind, name, _, _ in nodes.values() if kind == "metric"]
        terms = [name for kind, name, _, _ in nodes.values() if kind == "term"]
        uncovered = {"terms": terms, "certified_metrics": metrics, "message": NO_MATCH}
    if not_certified:
        # NO_MATCH would send Claude looking for another word for the metric.
        uncovered.pop("terms", None)
        uncovered |= {"not_certified": not_certified, "message": NOT_CERTIFIED}
    if not named:
        return {"matches": [], **uncovered}

    matches = named[:MATCHES]
    truncated = len(named) > MATCHES
    related: list[str] = []
    # Best match first, so what doesn't fit is a neighbour of the lowest-ranked ones.
    for node_id in matches:
        for other in _neighbours(node_id, edges):
            if other in matches or other in related:
                continue
            if len(matches) + len(related) < NODES:
                related.append(other)
            else:
                truncated = True

    def entry(node_id):
        kind, name, description, _ = nodes[node_id]
        if kind == "adr":
            linked = [m for m in matches if node_id in edges.get((m, "explained_by"), [])]
            names = [text for m in linked for _, text in _phrases(m, *nodes[m][:2], nodes[m][3])]
            description = _excerpt(description or "", names)
        elif kind == "term":
            description = None  # the glossary entry says it
        fields = {"id": node_id, "name": name, "description": description}
        return {key: value for key, value in fields.items() if value}

    glossary = []
    for node_id in matches:
        kind, name, why, properties = nodes[node_id]
        if kind == "term":
            readings = [
                {k: v for k, v in r.items() if k != "default" or v} for r in properties["readings"]
            ]
            ask_back = properties["ask_back"]
            glossary.append({"term": name, "ask_back": ask_back, "why": why, "readings": readings})

    result = {
        "matches": [entry(node_id) for node_id in matches],
        "related": [entry(node_id) for node_id in related],
        "glossary": glossary,
        "truncated": truncated,
    }
    return {key: value for key, value in result.items() if value} | uncovered
