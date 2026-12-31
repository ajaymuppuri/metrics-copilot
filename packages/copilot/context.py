"""What the server reads from the knowledge graph: the part one question needs (`get_context`),
matched as text, and the certified metrics with the tables behind them.
"""

import json
import re
from collections.abc import Collection
from pathlib import Path

import duckdb

from copilot.compare import additive
from copilot.graph import GRAPH
from copilot.ingest.glossary import words as _words

MATCHES = 5
# What an eval run can leave out of `get_context`, to see what it is worth (ADR-0044): the kind of
# node each piece is, or None for the metrics that can move one.
PIECES = {
    "adr": "adr",
    "columns": "column",
    "dimensions": "dimension",
    "glossary": "term",
    "measures": "measure",
    "movers": None,
    "uncertified": "uncertified",
}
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


def pieces(text: str) -> tuple[str, ...]:
    """The names in `text`, separated by commas, of PIECES."""
    names = tuple(sorted({name.strip() for name in text.split(",") if name.strip()}))
    if unknown := [name for name in names if name not in PIECES]:
        raise ValueError(
            f"No such piece of context: {', '.join(unknown)}. There are {', '.join(PIECES)}."
        )
    return names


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
    # So that the team takes its words: "the sales team" isn't the term "sales" stands for.
    if kind == "team":
        return [(0, f"{name} team")]
    # A time dimension stays out: a query takes `metric_time` for it, not the graph's name.
    if kind == "dimension" and properties.get("type") != "time":
        return [(0, name), (1, name.split("__")[-1].replace("_", " "))]
    return []


def _matches(question: str, nodes: dict) -> dict[str, set[range]]:
    """The ids the question names, best first, each with where its words are. A longer phrase takes
    its words, so that "net revenue" doesn't also give the term "revenue".
    """
    phrases = sorted(
        (-len(_words(text)), rank, node_id, _words(text))
        for node_id, (kind, name, _, properties) in nodes.items()
        for rank, text in _phrases(node_id, kind, name, properties)
    )
    words = _words(question)
    taken: set[range] = set()  # where a phrase was found
    found: dict[str, tuple[int, int]] = {}
    places: dict[str, set[range]] = {}
    for length, rank, node_id, phrase in phrases:
        for place in _find(words, phrase):
            # The same words give every node that goes by them; part of them gives none.
            if not any(other != place and set(other) & set(place) for other in taken):
                taken.add(place)
                found[node_id] = min(found.get(node_id, (rank, length)), (rank, length))
                places.setdefault(node_id, set()).add(place)
    order = sorted(found, key=lambda node_id: (found[node_id], node_id))
    return {node_id: places[node_id] for node_id in order}


def _neighbours(node_id: str, edges: dict) -> list[str]:
    """A term's readings, a dimension's column, or a metric's decision records, tables, inputs and
    measure.
    """

    return [
        *_to(edges, node_id, "explained_by"),
        *_tables(node_id, edges),
        *_to(edges, node_id, "uses_metric", "uses_measure", "can_mean", "reads_column"),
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


def _movers(metric: str, nodes: dict, edges: dict, details: dict) -> list[dict]:
    """The metrics that can move the metric with id `metric`, each with why and how long it takes.
    `breakdowns_there` gives the names of the breakdowns both have, if the other's are different.
    """

    def breakdowns(node_id: str) -> dict[str, str]:
        ids = _to(edges, node_id, "has_dimension")
        names = [nodes[d][1] for d in ids if nodes[d][3].get("type") != "time"]
        return {name.split("__")[-1]: name for name in names}

    own, found = breakdowns(metric), []
    for other in _to(edges, metric, "moved_by"):
        there = {own[k]: name for k, name in breakdowns(other).items() if k in own}
        named = {"breakdowns_there": there} if any(a != b for a, b in there.items()) else {}
        found.append({"metric": nodes[other][1]} | details[metric, other] | named)
    return found


def _load(path: Path | None) -> tuple[dict, dict, dict]:
    """The graph's nodes by id, the ids its edges lead to by (source, kind), and what its
    `can_mean` and `moved_by` edges hold by (source, destination).
    """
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
        details: dict[tuple[str, str], dict] = {}
        for src, kind, dst, properties in con.execute(
            "SELECT src, kind, dst, properties::VARCHAR FROM edges ORDER BY src, kind, dst"
        ).fetchall():
            edges.setdefault((src, kind), []).append(dst)
            if kind in ("can_mean", "moved_by"):
                details[src, dst] = json.loads(properties)
    return nodes, edges, details


def _for_team(
    entry: dict, question: str, given: set[range], team: str, names: list[str], teams: dict
) -> dict:
    """The glossary `entry` of a term for a user of `team`. `given` is where the question's words
    for the term are, `names` all the teams there are and `teams` those of each reading, by the name
    it points to (ADR-0015, ADR-0029).
    """
    used = {t: points_to for points_to, listed in teams.items() for t in listed}
    # A term no team has a reading of needs no team: its readings are the same to all.
    if not used:
        return entry
    words = _words(question)
    # "Our sales": a team's name that alone gave the term is the word for it, not the team.
    if len({tuple(words[i] for i in place) for place in given}) == 1:
        alone = {i for place in given for i in place}
        words = ["" if i in alone else word for i, word in enumerate(words)]
    named = [name for name in names if name != team and _find(words, _words(name))]
    if not named and team not in used:
        return entry
    entry = entry | {"readings": [r | {"teams": teams[r["points_to"]]} for r in entry["readings"]]}
    own = {}
    if team in used:
        whose, metric = team.title(), used[team]
        assumption = (
            f"Using {whose}'s definition of {entry['term']}, {metric}, because you're in {whose}."
        )
        own = {"use": metric, "assumption": assumption}
    if not named:
        return entry | {"ask_back": False} | own
    # A team's name can be an ordinary word, which only Claude can tell: it gets both ways.
    entry |= {"ask_back": any(n not in used for n in named), "named_teams": named}
    return entry | ({"if_ordinary_word": own} if own else {})


def certified_metrics(path: Path | None = None) -> dict[str, dict]:
    """By name, each certified metric's other names (`names`), its definition, the tables behind it
    and the names of its dimensions without their entity. `breakdowns` are those it can be split by,
    as a query takes them, and `additive` says whether its values can be added up.
    """
    nodes, edges, _ = _load(path)
    return {
        name: {
            "names": [text for _, text in _phrases(node_id, kind, name, properties)],
            "definition": description,
            "tables": sorted({nodes[t][1] for t in _tables(node_id, edges)}),
            "dimensions": {
                nodes[d][1].split("__")[-1] for d in _to(edges, node_id, "has_dimension")
            },
            "breakdowns": [
                nodes[d][1]
                for d in _to(edges, node_id, "has_dimension")
                if nodes[d][3].get("type") != "time"
            ],
            "additive": additive(node_id, nodes, edges),
        }
        for node_id, (kind, name, description, properties) in nodes.items()
        if kind == "metric" and properties.get("meta", {}).get("certified")
    }


def described_tables(names: Collection[str], path: Path | None = None) -> dict[str, dict]:
    """By name, the description of each of the tables `names`, and its columns with theirs."""
    nodes, edges, _ = _load(path)
    return {
        name: {
            "description": nodes[f"table:{name}"][2],
            "columns": {
                nodes[column][1]: nodes[column][2]
                for column in _to(edges, f"table:{name}", "has_column")
            },
        }
        for name in names
        if f"table:{name}" in nodes
    }


def get_context(
    question: str,
    path: Path | None = None,
    team: str | None = None,
    off: Collection[str] = (),
) -> dict:
    """What the graph holds on `question`, for a user of `team`, without the PIECES in `off`."""
    every, edges, details = _load(path)
    # What is left still finds its way over a node left out: a metric its table over its measure.
    without = {PIECES[name] for name in off}
    nodes = {node_id: node for node_id, node in every.items() if node[0] not in without}

    # A team takes its words but is no match of its own.
    places = _matches(question, nodes)
    named = [n for n in places if nodes[n][0] != "team"]
    # A question that also names one of a term's readings has said which it means.
    named = [n for n in named if not set(edges.get((n, "can_mean"), [])) & set(named)]
    # An uncertified metric only takes its words, and is told apart from what did match.
    not_certified = [nodes[n][1] for n in named if nodes[n][0] == "uncertified"]
    named = [n for n in named if nodes[n][0] != "uncertified"]
    # "Refunds by region" means the region of refunds, not that of another table's metrics.
    metrics = [m for n in named for m in (n, *_to(edges, n, "can_mean"))]
    theirs = {d for m in metrics for d in _to(edges, m, "has_dimension")}
    taken_names = {every[d][1].split("__")[-1] for d in theirs & set(named)}
    named = [
        n
        for n in named
        if nodes[n][0] != "dimension"
        or n in theirs
        or nodes[n][1].split("__")[-1] not in taken_names
    ]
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
            if other in matches or other in related or other not in nodes:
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
    metrics = []  # the question's: named, or what a term in it means
    for node_id in matches:
        kind, name, why, properties = nodes[node_id]
        if kind == "metric":
            metrics.append(node_id)
        if kind == "term":
            readings = [
                {k: v for k, v in r.items() if k != "default" or v} for r in properties["readings"]
            ]
            ask_back = properties["ask_back"]
            found = {"term": name, "ask_back": ask_back, "why": why, "readings": readings}
            if team:
                names = [n for k, n, _, _ in nodes.values() if k == "team"]
                teams = {
                    every[dst][1]: details[node_id, dst]["teams"]
                    for dst in edges[node_id, "can_mean"]
                }
                found = _for_team(found, question, places[node_id], team, names, teams)
                if ask_back and not found["ask_back"]:
                    del found["why"]  # it says why to ask
            glossary.append(found)
            means = edges[node_id, "can_mean"]
            metrics += [m for m in means if found.get("use") in (None, every[m][1])]

    result = {
        "matches": [entry(node_id) for node_id in matches],
        "related": [entry(node_id) for node_id in related],
        "glossary": glossary,
        "moved_by": {
            every[m][1]: movers
            for m in metrics
            if "movers" not in off and (movers := _movers(m, every, edges, details))
        },
        "truncated": truncated,
    }
    return {key: value for key, value in result.items() if value} | uncovered
