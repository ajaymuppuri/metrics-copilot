"""Which chart a result gets, by fixed rules from its rows (ADR-0045). Claude neither chooses nor
draws one, so a chart can't differ from the numbers.

A date column gives lines, one breakdown gives bars, and a comparison both periods side by side.
Anything else gives no chart, and its table is shown. The user can ask for another kind, such as
pies, which only a whole and its parts get.
"""

import datetime as dt
import itertools
import math
import re
from collections.abc import Callable, Iterable
from typing import Any

MAX_LINES = 5  # more can't be told apart
MAX_SLICES = 7  # and "Other"
MAX_BARS = 20
MAX_SIDE = 3  # periods beside each other, as bars of each part or as pies
MAX_MEASURES = 4  # each gets a chart of its own: their units can differ
MAX_POINTS = 1000
DATE = re.compile(r"(\d{4}-\d\d)(-\d\d)?([T ]00:00(:00(\.0+)?)?)?")
UNITS = ("day", "week", "month", "quarter", "year")
NUMBERED = re.compile(rf"(date_part|{'|'.join(UNITS)})\b.*", re.IGNORECASE)
PERIOD = re.compile(r"\d{4}-\d\d-\d\d to \d{4}-\d\d-\d\d")

# The kinds that a question can ask for, and what stands before one that it doesn't want.
WANTED = re.compile(
    r"\b(?:(?P<pies>pies?|donuts?)|(?P<bars>(?:bar|column) ?(?:chart|graph|plot)s?|"
    r"(?:as|in|into|to|use|show|draw|want|with) (?:a |the )?bars?)|"
    r"(?P<lines>line ?(?:chart|graph|plot)s?|(?:as|into|to|use|draw|with) (?:a |the )?lines?))\b"
)
UNWANTED = re.compile(
    r"\b(?:no|not|without|instead of|rather than)(?: as)?(?: an?| the| any)? $|"
    r"(?<!why )\b(?:don['’]?t|do not|never)\b(?: (?!but\b)[^\s,.;]+)* $"
)
TARGET = re.compile(r"\b(?:into|to|as)(?: an?| the)? $")  # "turn the bars into a pie"
# What a question may hold besides, if all it asks for is another chart of the same numbers.
FILLER = """
a actual again an and another are as at bar bars be but can chart charts could data display do
does doesnt donut donuts draw get give graph graphical graphs i in instead into isnt it just
like line lines make me now numbers of ok pie pies please plot plots proper put rather real
redraw result same see show switch than that the them these this those to turn use want was
wasnt were werent why with would you
"""

Words = Callable[[Any], str]
# Whether the values of a column can be added up.
Adds = Callable[[str], bool]


def wanted(question: str) -> str | None:
    """The kind of chart that a question asks for, if it does."""
    kinds = _kinds(question)
    return next((kind for kind, target in kinds if target), kinds[0][0] if kinds else None)


def _kinds(question: str) -> list[tuple[str, bool]]:
    """Each kind that is named and not turned down, and whether it is what others turn into."""
    asked = question.lower()
    return [
        (
            found.lastgroup,
            bool(TARGET.search(before) or found[0].startswith(("into ", "to ", "as "))),
        )
        for found in WANTED.finditer(asked)
        if not UNWANTED.search(before := asked[: found.start()])
    ]


def only_redraws(question: str) -> bool:
    """Whether it asks for nothing but another chart, as "show that as a pie" does. Anything less
    clear is for Claude: it holds another word, turns a chart down or names two kinds.
    """
    asked = re.findall(r"\w+", re.sub(r"['’]", "", question.lower()))
    kinds = _kinds(question)
    named = {word[:3] for word in asked if re.match(r"(?:pie|donut|bar|line)s?$", word)}
    clear = len(named) == 1 or sum(target for _, target in kinds) == 1
    return bool(kinds) and clear and set(asked) <= set(FILLER.split())


def charts(
    table: dict[str, Any],
    words: Words,
    *,
    certified: bool = True,
    kind: str | None = None,
    adds: Adds = lambda _: False,
) -> list[dict[str, Any]]:
    """The charts of a table, as the page draws them. None for one that stays a table. `kind` is
    bars or lines if the user asked for them: they are taken where they fit.
    """
    columns, rows = table["columns"], table["rows"]
    if len(columns) > 3 and columns[-1] == "change" and PERIOD.fullmatch(columns[-2]):
        return _comparison(columns, rows)
    if not (read := _read(table, certified)):
        return []
    measures, dates, others = read
    if len(dates) == 1:
        return _over_time(columns, rows, measures, dates[0], others, words, kind, adds)
    if not dates and len(others) == 1:
        return _bars(columns, rows, measures, others[0], words)
    return []


def _read(table: dict[str, Any], certified: bool) -> tuple[list[int], list[int], list[int]] | None:
    """The places of the columns that are measures, dates and other breakdowns. None if a chart
    could mislead.
    """
    columns, rows = table["columns"], table["rows"]
    if table["title"]:
        return None  # an A/B test: bars of its rates would hide how uncertain a difference is
    if len(rows) < 2 or len(set(columns)) < len(columns):
        return None
    measures, parts = [], []
    for at in range(len(columns)):
        values = [row[at] for row in rows]
        if all(value is None for value in values):
            return None
        (measures if all(_number(value) for value in values) else parts).append(at)
    # An id beside its name is no breakdown of its own, unless two share a name.
    for at in [at for at in parts if columns[at].endswith("_id")]:
        name = columns[at].removesuffix("_id") + "_name"
        if name in columns:
            both = {(row[at], row[columns.index(name)]) for row in rows}
            if len({name for _, name in both}) < len(both):
                return None
            parts.remove(at)
    if not 0 < len(measures) <= MAX_MEASURES or not 0 < len(parts) <= 2:
        return None
    if any(NUMBERED.fullmatch(columns[at]) or _years(row[at] for row in rows) for at in measures):
        return None  # a year or a month as a number is no measure
    if any("variant" in columns[at] for at in parts):
        return None  # as for an A/B test
    if not certified and any("currency" in columns[at] for at in parts):
        return None  # SQL reads amounts as they were paid, while a metric has converted them
    dates = [at for at in parts if any(_date(row[at]) for row in rows)]
    if not all(_date(row[at]) for row in rows for at in dates):
        return None  # a row without a date has no place on a line
    return measures, dates, [at for at in parts if at not in dates]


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
    gap = min(((b - a).days for a, b in itertools.pairwise(days)), default=None)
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


def _over_time(
    columns: list[str],
    rows: list[list[Any]],
    measures: list[int],
    date: int,
    others: list[int],
    words: Words,
    kind: str | None,
    adds: Adds,
) -> list[dict[str, Any]]:
    """Lines, where a date without a row is a gap and not a zero. Up to three periods of more parts
    than lines can show are bars beside each other. Of more periods, the highest parts are drawn.
    """
    part = others[0] if others else None
    found = {(_date(row[date]), None if part is None else row[part]): row for row in rows}
    names = list(dict.fromkeys(name for _, name in found))
    days = sorted({day for day, _ in found})
    same = len({_name(name) for name in names}) < len(names)
    if len(found) < len(rows) or same or (unit := _unit(columns[date], days)) is None:
        return []
    side = [_label(day, unit)[0] for day in days]
    if part is None and kind == "bars" and len(days) <= MAX_BARS:
        parts, periods = list(zip(side, days, strict=True)), [(None, "")]
        cells = {(None, day): row for (day, _), row in found.items()}
        return _beside(columns, measures, cells, parts, periods, words(columns[date]), words)
    crowded = len(names) > MAX_LINES and kind != "lines"
    few = len(days) == 1 or (len(days) <= MAX_SIDE and (crowded or kind == "bars"))
    if part is not None and few and len(names) <= MAX_BARS:
        last = {name: found[day, name][measures[0]] for day, name in found if day == days[-1]}
        names.sort(key=lambda name: (last.get(name) is None, -(last.get(name) or 0)))
        parts = [(_name(name), name) for name in names]
        periods = list(zip(days, side, strict=True))
        return _beside(columns, measures, found, parts, periods, words(columns[part]), words)
    if len(days) < 2:
        return []
    every = [days[0]]
    while every[-1] < days[-1] and len(every) < MAX_POINTS:
        every.append(_next(every[-1], unit))
    if not set(days) <= set(every):
        return []
    labels = [_label(day, unit) for day in every]
    by = f" by {words(columns[date])}" + (f" and {words(columns[part])}" if others else "")
    made = []
    for at in measures:
        lines = {
            name: [row[at] if (row := found.get((day, name))) else None for day in every]
            for name in names
        }
        note = {}
        if len(names) > MAX_LINES:
            whole = adds(columns[at])
            order = sorted(names, key=lambda name: -_height(lines[name], whole))
            lines = {name: lines[name] for name in order[:MAX_LINES]}
            said = f"The {MAX_LINES} highest of {len(names)}, by their "
            said += f"{'total' if whole else 'average'} here. The table has all of them."
            note = {"note": said}
        made.append(
            {
                "kind": "lines",
                "title": words(columns[at]) + by,
                "labels": [whole for whole, _ in labels],
                "ticks": [short for _, short in labels],
                "series": [
                    {
                        "name": words(columns[at]) if part is None else _name(name),
                        "values": values,
                    }
                    for name, values in lines.items()
                ],
            }
            | note
            | _span(*itertools.chain(*lines.values()))
        )
    return made


def _height(values: list[float | None], whole: bool) -> float:
    """The total of a line, or the average if its values can't be added up."""
    known = [value for value in values if value is not None]
    return math.fsum(known) / (1 if whole else len(known) or 1)


def _beside(
    columns: list[str],
    measures: list[int],
    cells: dict[tuple[Any, Any], list[Any]],
    parts: list[tuple[str, Any]],
    periods: list[tuple[Any, str]],
    by: str,
    words: Words,
) -> list[dict[str, Any]]:
    """Bars for each part, one for each period. `cells` has the rows by period and part."""
    made = []
    for at in measures:
        groups = [
            {
                "label": label,
                "values": [
                    row[at] if (row := cells.get((period, part))) else None for period, _ in periods
                ],
            }
            for label, part in parts
        ]
        when = f", {periods[0][1]}" if len(periods) == 1 and periods[0][1] else ""
        made.append(
            {
                "kind": "bars",
                "title": f"{words(columns[at])} by {by}{when}",
                "series": [label for _, label in periods],
                "groups": groups,
            }
            | _span(*(value for group in groups for value in group["values"]))
        )
    return made


def pies(
    table: dict[str, Any], words: Words, *, certified: bool, adds: Adds, cut: bool = False
) -> tuple[list[dict[str, Any]], str]:
    """A pie for each period, of up to three, and why there is none of a measure. Only parts that
    make a whole get one: they can be added up, none is below zero, and none is missing.
    """
    if cut:
        return [], "No pie: there are more rows than these, so they don't make the whole."
    columns, rows = table["columns"], table["rows"]
    read = _read(table, certified)
    if not read or len(read[1]) > 1 or len(read[2]) != 1:
        return [], "No pie: this result isn't one number for each part of a whole."
    measures, dates, [part] = read
    found = {(_date(row[dates[0]]) if dates else None, row[part]): row for row in rows}
    names = list(dict.fromkeys(name for _, name in found))
    days = sorted({day for day, _ in found}) if dates else [None]
    if len(found) < len(rows) or len({_name(name) for name in names}) < len(names):
        return [], "No pie: this result isn't one number for each part of a whole."
    if len(days) > MAX_SIDE:
        few = f"up to {MAX_SIDE}"
        return [], f"No pie: it shows one period, and this has {len(days)}. Ask for {few}."
    unit = _unit(columns[dates[0]], days) if dates else None
    made, why = [], []
    for at in measures:
        name = words(columns[at])
        if not adds(columns[at]):
            why.append(
                f"No pie: the values of {name} don't add up to a whole."
                if certified
                else f"No pie: the SQL doesn't plainly give all parts of a whole as {name}."
            )
            continue
        values = {key: row[at] for key, row in found.items()}
        if any(value is None for value in values.values()):
            why.append(f"No pie: {name} isn't known for every part.")
            continue
        if below := [_name(one) for (_, one), value in values.items() if value < 0]:
            said = ", ".join(dict.fromkeys(below))
            why.append(f"No pie: {name} is below zero for {said}.")
            continue
        if not all(any(values.get((day, one)) for one in names) for day in days):
            why.append(f"No pie: {name} adds up to zero.")
            continue
        # The same parts in the same order and colours in each pie.
        order = sorted(names, key=lambda n: -math.fsum(values.get((day, n)) or 0 for day in days))
        top, rest = order[:MAX_SLICES], order[MAX_SLICES:]
        drawn = []
        for day in days:
            slices = [values.get((day, one)) for one in top]  # None without a row
            if rest:
                slices.append(round(math.fsum(values.get((day, one), 0) for one in rest), 6))
            label = "" if day is None else _label(day, unit)[0] if unit else str(day)
            drawn.append(
                {
                    "label": label,
                    "values": slices,
                    "total": round(math.fsum(value or 0 for value in slices), 6),
                }
            )
        made.append(
            {
                "kind": "pies",
                "column": at,
                "title": f"{name} by {words(columns[part])}",
                "note": f"Other: {', '.join(map(_name, rest))}." if rest else "",
                "names": [_name(one) for one in top] + ([f"Other ({len(rest)})"] if rest else []),
                "pies": drawn,
            }
        )
    return made, " ".join(why)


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
