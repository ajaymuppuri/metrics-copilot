"""Which chart a result gets, by fixed rules from its rows (ADR-0045). Claude neither chooses nor
draws one, so a chart can't differ from the numbers.

A date column gives lines, one breakdown gives bars, and a comparison both periods side by side.
Anything else gives no chart, and its table is shown.
"""

import datetime as dt
import itertools
import re
from collections.abc import Callable, Iterable
from typing import Any

MAX_LINES = 5  # more can't be told apart
MAX_BARS = 20
MAX_MEASURES = 4  # each gets a chart of its own: their units can differ
MAX_POINTS = 1000
DATE = re.compile(r"(\d{4}-\d\d)(-\d\d)?([T ]00:00(:00(\.0+)?)?)?")
UNITS = ("day", "week", "month", "quarter", "year")
NUMBERED = re.compile(rf"(date_part|{'|'.join(UNITS)})\b.*", re.IGNORECASE)
PERIOD = re.compile(r"\d{4}-\d\d-\d\d to \d{4}-\d\d-\d\d")

Words = Callable[[Any], str]


def charts(table: dict[str, Any], words: Words, *, certified: bool = True) -> list[dict[str, Any]]:
    """The charts of a table, as the page draws them. None for one that stays a table."""
    columns, rows = table["columns"], table["rows"]
    if len(columns) > 3 and columns[-1] == "change" and PERIOD.fullmatch(columns[-2]):
        return _comparison(columns, rows)
    if table["title"]:
        return []  # an A/B test: bars of its rates would hide how uncertain a difference is
    if len(rows) < 2 or len(set(columns)) < len(columns):
        return []
    measures, parts = [], []
    for at in range(len(columns)):
        values = [row[at] for row in rows]
        if all(value is None for value in values):
            return []
        (measures if all(_number(value) for value in values) else parts).append(at)
    # An id beside its name is no breakdown of its own, unless two share a name.
    for at in [at for at in parts if columns[at].endswith("_id")]:
        name = columns[at].removesuffix("_id") + "_name"
        if name in columns:
            both = {(row[at], row[columns.index(name)]) for row in rows}
            if len({name for _, name in both}) < len(both):
                return []
            parts.remove(at)
    if not 0 < len(measures) <= MAX_MEASURES or not 0 < len(parts) <= 2:
        return []
    if any(NUMBERED.fullmatch(columns[at]) or _years(row[at] for row in rows) for at in measures):
        return []  # a year or a month as a number is no measure
    if any("variant" in columns[at] for at in parts):
        return []  # as for an A/B test
    if not certified and any("currency" in columns[at] for at in parts):
        return []  # SQL reads amounts as they were paid, while a metric has converted them
    dates = [at for at in parts if any(_date(row[at]) for row in rows)]
    if not all(_date(row[at]) for row in rows for at in dates):
        return []  # a row without a date has no place on a line
    others = [at for at in parts if at not in dates]
    if len(dates) == 1:
        return _lines(columns, rows, measures, dates[0], others, words)
    if not dates and len(others) == 1:
        return _bars(columns, rows, measures, others[0], words)
    return []


def _number(value: Any) -> bool:
    return value is None or (isinstance(value, (int, float)) and not isinstance(value, bool))


def _years(values: Iterable[Any]) -> bool:
    return all(isinstance(value, int) and 1900 <= value <= 2100 for value in values)


def _date(value: Any) -> dt.date | None:
    found = DATE.fullmatch(value) if isinstance(value, str) else None
    try:
        return dt.date.fromisoformat(found[1] + (found[2] or "-01")) if found else None
    except ValueError:
        return None


def _span(*values: float | None) -> dict[str, float]:
    """The ends of the scale. It always has the zero, so that no difference looks bigger."""
    known = [value for value in values if value is not None]
    return {"low": min(0, *known, 0), "high": max(0, *known, 0)}


def _next(day: dt.date, unit: str) -> dt.date:
    if unit in ("day", "week"):
        return day + dt.timedelta(days=1 if unit == "day" else 7)
    months = day.year * 12 + day.month - 1 + {"month": 1, "quarter": 3, "year": 12}[unit]
    return dt.date(months // 12, months % 12 + 1, 1)


def _unit(column: str, days: list[dt.date]) -> str | None:
    """What each date stands for, by the column's name. Other dates are days if two follow each
    other. If none do, it can't be told whether days are missing between them.
    """
    if named := [word for word in re.findall(r"[a-z]+", column.lower()) if word in UNITS]:
        return named[-1]
    gap = min((b - a).days for a, b in itertools.pairwise(days))
    return "day" if gap == 1 else None


def _label(day: dt.date, unit: str) -> tuple[str, str]:
    """A point's whole name, and the short one for the axis."""
    if unit == "year":
        return str(day.year), str(day.year)
    if unit == "quarter":
        return (name := f"Q{(day.month + 2) // 3} {day.year}"), name
    if unit == "month":
        return (name := f"{day:%b %Y}"), name
    short = f"{day.day} {day:%b}"
    return f"{'week of ' if unit == 'week' else ''}{short} {day.year}", short


def _lines(
    columns: list[str],
    rows: list[list[Any]],
    measures: list[int],
    date: int,
    others: list[int],
    words: Words,
) -> list[dict[str, Any]]:
    """A date without a row is a gap in the line, not a zero."""
    part = others[0] if others else None
    found = {(_date(row[date]), None if part is None else row[part]): row for row in rows}
    names = list(dict.fromkeys(name for _, name in found))
    days = sorted({day for day, _ in found})
    same = len({_name(name) for name in names}) < len(names)
    if len(found) < len(rows) or same or len(days) < 2 or len(names) > MAX_LINES:
        return []
    if (unit := _unit(columns[date], days)) is None:
        return []
    every = [days[0]]
    while every[-1] < days[-1] and len(every) < MAX_POINTS:
        every.append(_next(every[-1], unit))
    if not set(days) <= set(every):
        return []
    labels = [_label(day, unit) for day in every]
    by = f" by {words(columns[date])}" + (f" and {words(columns[part])}" if others else "")
    return [
        {
            "kind": "lines",
            "title": words(columns[at]) + by,
            "labels": [whole for whole, _ in labels],
            "ticks": [short for _, short in labels],
            "series": [
                {
                    "name": words(columns[at]) if part is None else _name(name),
                    "values": [
                        row[at] if (row := found.get((day, name))) else None for day in every
                    ],
                }
                for name in names
            ],
        }
        | _span(*(row[at] for row in rows))
        for at in measures
    ]


def _name(part: Any) -> str:
    return "not known" if part is None else str(part)


def _bars(
    columns: list[str], rows: list[list[Any]], measures: list[int], part: int, words: Words
) -> list[dict[str, Any]]:
    """The biggest first, in the same order for each measure."""
    if len(rows) > MAX_BARS or len({_name(row[part]) for row in rows}) < len(rows):
        return []
    first = measures[0]
    rows = sorted(rows, key=lambda row: (row[first] is None, -(row[first] or 0)))
    return [
        {
            "kind": "bars",
            "title": f"{words(columns[at])} by {words(columns[part])}",
            "series": [words(columns[at])],
            "groups": [{"label": _name(row[part]), "values": [row[at]]} for row in rows],
        }
        | _span(*(row[at] for row in rows))
        for at in measures
    ]


def _comparison(columns: list[str], rows: list[list[Any]]) -> list[dict[str, Any]]:
    """Both periods of each part, with one chart for each breakdown and one scale for all."""
    if not rows:
        return []
    made: dict[str, dict[str, Any]] = {}
    span = _span(*(value for row in rows for value in row[-3:-1]))
    for row in rows:
        # The whole has one name before its numbers, a part also what it is split by.
        title = row[0] if len(columns) == 5 else ""
        chart = {"kind": "bars", "title": title, "series": columns[-3:-1], "groups": []}
        group = {"label": _name(row[-4]), "values": row[-3:-1], "change": row[-1]}
        made.setdefault(title, chart | span)["groups"].append(group)
    return list(made.values())
