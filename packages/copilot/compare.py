"""Where a change in a certified metric comes from: the metric in two periods, per part of each
breakdown and on the largest days, and what is usual (ADR-0040).

Every number is a sum of the platform's own daily values. So only a metric that can be added up over
days and parts can be compared (`additive`), and a rate can't.
"""

import asyncio
import datetime as dt
import re
from collections.abc import Awaitable, Callable, Mapping, Sequence
from typing import Any

WEEKS = 4  # what is usual: with older weeks a growing business makes every drop look normal
PARTS = 10  # of a breakdown, those that changed most
DAYS = 3  # the largest of each period
DAY = dt.timedelta(days=1)

Span = tuple[dt.date, dt.date]  # its first and last day
Ask = Callable[[dict], Awaitable[dict]]  # a metric query's arguments to its result


def additive(node_id: str, nodes: Mapping, edges: Mapping) -> bool:
    """Whether the graph's metric can be added up: a sum or count, or a formula that only adds and
    subtracts metrics that can.
    """
    _, _, _, properties = nodes[node_id]
    if properties.get("type") == "simple":
        measures = [nodes[m][3] for m in edges.get((node_id, "uses_measure"), [])]
        return bool(measures) and all(
            m.get("agg") in ("sum", "count") and m.get("adds_up") for m in measures
        )
    if properties.get("type") != "derived" or not properties.get("unshifted"):
        return False
    inputs = {nodes[m][1]: m for m in edges.get((node_id, "uses_metric"), [])}
    formula = re.sub(r"\s", "", properties.get("expr") or "")
    names = re.split(r"[+-]", formula.removeprefix("-"))
    # An alias, a number or a bracket is none of the inputs' names.
    return all(name in inputs and additive(inputs[name], nodes, edges) for name in names)


def weeks_before(start: dt.date, first: dt.date | None) -> list[Span]:
    """The last full weeks before `start`, oldest first, of those the data covers from its `first`
    day. A week is any 7 days, counted from `start`.
    """
    begins = [start - 7 * DAY * back for back in range(WEEKS, 0, -1)]
    return [(day, day + 6 * DAY) for day in begins if first and day >= first]


def weeks_in(period: Span, last: dt.date | None) -> list[Span]:
    """The full weeks of `period`, counted from its start, up to the data's `last` day."""
    until = min(period[1], last or dt.date.min)
    count = max((until - period[0] + DAY).days // 7, 0)
    begins = [period[0] + 7 * DAY * week for week in range(count)]
    return [(day, day + 6 * DAY) for day in begins]


def _joined(spans: Sequence[Span]) -> list[Span]:
    """The same days in as few spans as possible."""
    joined: list[Span] = []
    for start, end in sorted(spans):
        if joined and start <= joined[-1][1] + DAY:
            joined[-1] = (joined[-1][0], max(joined[-1][1], end))
        else:
            joined.append((start, end))
    return joined


async def _daily(ask: Ask, query: dict, span: Span) -> list[tuple[Any, dt.date, float]]:
    """(part, day, value) for each row. A result that is cut off is asked for in two halves."""
    payload = await ask(query | {"start": str(span[0]), "end": str(span[1])})
    if payload.get("truncated"):
        if span[0] == span[1]:
            raise ValueError("One day alone has more rows than the platform returns.")
        middle = span[0] + (span[1] - span[0]) // 2
        halves = (span[0], middle), (middle + DAY, span[1])
        return [row for half in halves for row in await _daily(ask, query, half)]
    columns = payload["columns"]
    [metric], (day, *dimension) = query["metrics"], query["group_by"]
    at = [columns.index(name) for name in (*dimension, day, metric)]
    rows = [[row[i] for i in at] for row in payload["rows"]]
    return [
        (part[0] if part else None, dt.date.fromisoformat(day[:10]), value)
        for *part, day, value in rows
        if value is not None
    ]


def _sum(days: Mapping[dt.date, float], span: Span) -> float:
    # Rounded, as a sum of floats has digits that mean nothing.
    return round(sum(value for day, value in days.items() if span[0] <= day <= span[1]), 6)


def _summary(
    days: Mapping[dt.date, float], before: Span, after: Span, usual: list[Span], weeks: list[Span]
) -> dict[str, Any]:
    old, new = _sum(days, before), _sum(days, after)
    found: dict[str, Any] = {"before": old, "after": new, "change": round(new - old, 6)}
    if usual:
        values = [_sum(days, week) for week in usual]
        low, high = min(values), max(values)
        found["usual_week"] = [low, high]
        found["weeks"] = [
            [value, "below" if value < low else "above" if value > high else "inside"]
            for value in (_sum(days, week) for week in weeks)
        ]
    return found


async def compare(
    ask: Ask,
    metric: str,
    breakdowns: Sequence[str],
    before: Span,
    after: Span,
    where: list[str] | None = None,
    first: dt.date | None = None,
    last: dt.date | None = None,
) -> dict[str, Any]:
    """`metric` in the two periods. The data goes from the day `first` to the day `last`."""
    weeks = weeks_in(after, last)
    usual = weeks_before(after[0], first) if weeks else []  # a day is no match for a week
    # A unit's name says the same as its id, and more.
    breakdowns = [b for b in breakdowns if f"{b.removesuffix('_id')}_name" not in breakdowns]
    spans = _joined([before, after, *usual])
    base = {"metrics": [metric]} | ({"where": where} if where else {})
    by_day = "metric_time__day"
    queries = [base | {"group_by": [by_day, *dimension]} for dimension in ([], *zip(breakdowns))]
    results = await asyncio.gather(
        *(_daily(ask, query, span) for query in queries for span in spans)
    )

    tables = []  # per query: the daily values of each part
    for i in range(len(queries)):
        parts: dict[Any, dict[dt.date, float]] = {}
        for rows in results[i * len(spans) : (i + 1) * len(spans)]:
            for part, day, value in rows:
                parts.setdefault(part, {})[day] = value
        tables.append(parts)
    total, *split = tables
    days = total.get(None, {})

    def largest(period: Span) -> list[list]:
        inside = [(day, value) for day, value in days.items() if period[0] <= day <= period[1]]
        inside.sort(key=lambda item: (-abs(item[1]), item[0]))
        return [[str(day), value] for day, value in inside[:DAYS]]

    by, one_part_only = {}, {}
    for name, parts in zip(breakdowns, split, strict=True):
        found = [
            {"part": part} | _summary(series, before, after, usual, weeks)
            for part, series in parts.items()
        ]
        if len(found) == 1:  # the total again
            one_part_only[name] = found[0]["part"]
        elif found:
            found.sort(key=lambda part: (-abs(part["change"]), str(part["part"])))
            by[name] = {"parts": found[:PARTS]}
            if len(found) > PARTS:
                by[name]["smaller_changes_left_out"] = len(found) - PARTS

    def text(span: Span) -> dict[str, str]:
        return {"start": str(span[0]), "end": str(span[1])}

    return {
        "metric": metric,
        **({"where": where} if where else {}),
        "periods": {"before": text(before), "after": text(after)},
        "usual_weeks": [text(week) for week in usual],
        "weeks_after": [text(week) for week in weeks],
        "total": _summary(days, before, after, usual, weeks),
        "largest_days": {"before": largest(before), "after": largest(after)},
        "by": by,
        "one_part_only": one_part_only,
        "queries": [query | text(span) for query in queries for span in spans],
    }
