"""Days without rows that probably never arrived, and changes in what is counted (ADR-0043).

Which kinds of rows come nearly every day, and which counts changed, is in the deployment's
source.yaml (`daily_rows`, `counting_changes`). So is what to look into once rows are missing
(`look_into`, ADR-0046).
"""

import datetime as dt
import re
from collections.abc import Iterable, Mapping, Sequence
from typing import Any, NamedTuple

import duckdb

DAYS = 3  # so many days in a row without a row are a gap, if no other time without is as long
# A kind has a first day of its own, in total and in each part, but it ends when its table does:
# the last days can be missing too.
FIND = """
WITH days AS (
    SELECT DISTINCT NULL AS part, {day} AS day FROM {table} WHERE {rows}
    UNION SELECT DISTINCT {part}, {day} FROM {table} WHERE {rows}
    UNION SELECT part, (SELECT max({day}) + 1 FROM {table})
        FROM (SELECT DISTINCT {part} AS part FROM {table} WHERE {rows} UNION SELECT NULL)
),
gaps AS (
    SELECT part, lag(day) OVER (PARTITION BY part ORDER BY day) + 1 AS first, day - 1 AS last
    FROM days
)
SELECT part, any_value(first)::DATE, any_value(last)::DATE FROM gaps
WHERE last - first >= {days} - 1
GROUP BY part HAVING count(*) = 1 ORDER BY part NULLS FIRST
"""
# What else came on the days of a gap. Only what also came shortly before or after is named, so that
# nobody wonders about what never comes.
AROUND = 7  # days before and after
LOOK = """
SELECT {column}::VARCHAR, count(*) FILTER ({day} BETWEEN $first AND $last) > 0
FROM {table}
WHERE {day} BETWEEN $first::DATE - {around} AND $last::DATE + {around}
    AND {column} IS NOT NULL AND {which}
GROUP BY ALL ORDER BY ALL
"""
# How many of another kind came a day: on the days of the gap, and on the quietest day around it. Only
# days that its table covers count.
OTHER = """
WITH days AS (
    SELECT unnest(generate_series(
        greatest($first::DATE - {around}, min({day})), least($last::DATE + {around}, max({day})),
        INTERVAL 1 DAY
    ))::DATE AS on_day FROM {table}
),
counts AS (
    SELECT on_day, (SELECT count(*) FROM {table} WHERE {day} = days.on_day AND {which}) AS n
    FROM days
)
SELECT avg(n) FILTER (on_day BETWEEN $first AND $last),
    min(n) FILTER (on_day NOT BETWEEN $first AND $last)
FROM counts
"""
# The start of every `days_missing` message's second sentence, which `make follow-ups` looks for.
PROBABLY = "The rows are probably missing"


class Gap(NamedTuple):
    name: str  # the rows, in words
    table: str
    part: str | None  # of the business, None for all of it
    first: dt.date
    last: dt.date
    looked: tuple[str, ...] = ()  # what else came on these days, in words


def _other(con: duckdb.DuckDBPyConnection, kind: Mapping[str, Any], gap: Gap) -> str | None:
    """Whether another kind of row also fell on the days of `gap`, in the same part."""
    which, given = f"({kind['rows']})", {"first": gap.first, "last": gap.last}
    if gap.part is not None:
        which += f" AND {kind['part']} = $part"
        given["part"] = gap.part
    sql = OTHER.format(day=kind["day"], table=kind["tables"][0], around=AROUND, which=which)
    here, quietest = con.execute(sql, given).fetchone()
    if here is None or not quietest:
        return None  # not covered, or it often has none: that says nothing
    how = "none came" if not here else "fewer than usual" if here < quietest else "as usual"
    name = kind["name"] + (f" of {gap.part}" if gap.part else "")
    return f"{name[0].upper()}{name[1:]}: {how}."


def _look(
    con: duckdb.DuckDBPyConnection, kinds: Mapping[str, Mapping[str, Any]], gap: Gap
) -> tuple[str, ...]:
    """What the `look_into` of the gap's kind finds, a sentence each. `kinds` are all, by name.

    With a `column`, `of` says which rows are split by it: the `part`'s other rows, the same `rows`
    in other parts, or `both`, the missing rows themselves. With a `kind`, that one is looked at.
    It never says how many came: a count would be an uncertified number beside a certified one.
    """
    kind = kinds[gap.name]
    found = []
    for look in kind.get("look_into", ()):
        if "kind" in look:
            if other := _other(con, kinds[look["kind"]], gap):
                found.append(other)
            continue
        of, what = look["of"], look["what"]
        if of == "rows" and gap.part is None:
            continue  # they are missing in every part
        which = [f"({kind['rows']})" if of != "part" else f"NOT ({kind['rows']})"]
        given = {"first": gap.first, "last": gap.last}
        if gap.part is not None:
            which.append(f"{kind['part']} {'<>' if of == 'rows' else '='} $part")
            given["part"] = gap.part
        sql = LOOK.format(
            column=look["column"],
            day=kind["day"],
            table=gap.table,
            around=AROUND,
            which=" AND ".join(which),
        )
        rows = con.execute(sql, given).fetchall()
        if not rows:
            continue
        came, stayed = ([name for name, here in rows if here is wanted] for wanted in (True, False))
        whose = f" of {gap.part}" if gap.part else ""
        title = {
            "part": f"other {what}{whose}",
            "rows": f"{gap.name} of other {what}",
            "both": f"{gap.name}{whose} by {what}",
        }[of]
        said = f"{title[0].upper()}{title[1:]}"
        if came:
            said += f" still came: {', '.join(came)}"
            said += f"; not: {', '.join(stayed)}" if stayed else ""
        else:
            said += f" came for none of: {', '.join(stayed)}"
        found.append(f"{said.removesuffix('.')}.")
    return tuple(found)


def read(
    con: duckdb.DuckDBPyConnection,
    daily_rows: Iterable[Mapping[str, Any]],
    *,
    metrics: Sequence[str] = (),
    table: str | None = None,
) -> list[Gap]:
    """The gaps behind `metrics`, or in `table`."""
    found = []
    kinds = {kind["name"]: kind for kind in daily_rows}
    for kind in kinds.values():
        if table not in kind["tables"] and not set(metrics) & set(kind["metrics"]):
            continue
        looked_at = kind["tables"][0]
        sql = FIND.format(**{**kind, "table": looked_at, "days": DAYS})
        rows = con.execute(sql).fetchall()
        everywhere = [(first, last) for part, first, last in rows if part is None]
        for part, first, last in rows:
            # Said once if they are missing everywhere.
            if part is None or not any(a <= first and last <= b for a, b in everywhere):
                gap = Gap(kind["name"], looked_at, part, first, last)
                try:
                    looked = _look(con, kinds, gap)
                except duckdb.Error as error:  # the gap itself is still said
                    looked = (f"Couldn't look into all of it: {error}.",)
                found.append(gap._replace(looked=looked))
    return found


def warnings(
    gaps: Iterable[Gap],
    changes: Iterable[Mapping[str, Any]],
    spans: Sequence[tuple[dt.date | None, dt.date | None]] = ((None, None),),
) -> list[dict[str, str]]:
    """What Claude has to say about numbers of the days in `spans`. An open side is None."""
    spans = [(start or dt.date.min, end or dt.date.max) for start, end in spans]
    found = []
    for gap in gaps:
        if any(start <= gap.last and gap.first <= end for start, end in spans):
            where = f"of {gap.part}" if gap.part else "at all"
            message = (
                f"{gap.table} has no {gap.name} {where} from {gap.first} to {gap.last}, though "
                f"they otherwise come nearly every day. {PROBABLY}: don't call "
                "it zero or a fall. A number of these days is too low"
                + (f", unless it leaves out {gap.part}." if gap.part else ".")
            )
            if gap.looked:
                message += (
                    f" On these days, of what came within {AROUND} days of them: "
                    f"{' '.join(gap.looked)} Say in a sentence or two how far the gap goes. Why "
                    "the rows are missing can't be seen here, only in the logs of the load."
                )
            found.append({"code": "days_missing", "message": message})
    first, last = min(start for start, _ in spans), max(end for _, end in spans)
    for change in changes:
        if first < change["since"] <= last:
            message = (
                f"Since {change['since']}, {change['what']} So don't compare numbers from before "
                "that day with later ones as if they counted the same."
            )
            found.append({"code": "counting_changed", "message": message})
    return found


def unchecked(why: object) -> dict[str, str]:
    """The warning when the gaps couldn't be read."""
    message = f"Couldn't look for missing days, so some may be missing without a warning: {why}"
    return {"code": "days_not_checked", "message": message}


def days_of(sql: str, day: str) -> tuple[dt.date | None, dt.date | None]:
    """The first and last day a query asks about, as its text compares the column `day` with dates.

    An open side is None. Both are, if the text has a date in any other place, or if a comparison
    may not hold for the whole query: a warning too many is better than one too few.
    """
    date = r"(?:DATE\s*)?'(\d{4}-\d\d-\d\d)'"
    column = rf"(?<![\w.])(?:\w+\.)?{re.escape(day)}\s*"
    whole = re.findall(rf"{column}BETWEEN\s*{date}\s*AND\s*{date}", sql, re.IGNORECASE)
    sides = re.findall(rf"{column}(<=|>=|<|>|=)\s*{date}(?!\s*[-+:])", sql, re.IGNORECASE)
    if 2 * len(whole) + len(sides) != len(re.findall(r"\d{4}-\d", sql)):
        return None, None
    unclear = (
        rf"--|/\*|\bAS\s+\"?{re.escape(day)}\b|\b(OR|NOT|CASE|FILTER|UNION|WITH|SELECT.*SELECT)\b"
    )
    if re.search(unclear, sql, re.IGNORECASE | re.DOTALL):
        return None, None
    try:
        starts = [dt.date.fromisoformat(first) for first, _ in whole]
        ends = [dt.date.fromisoformat(last) for _, last in whole]
        for sign, text in sides:
            named = dt.date.fromisoformat(text)
            if sign in (">", ">=", "="):
                starts.append(named + dt.timedelta(days=sign == ">"))
            if sign in ("<", "<=", "="):
                ends.append(named - dt.timedelta(days=sign == "<"))
    except ValueError:
        return None, None
    return max(starts, default=None), min(ends, default=None)


def changes_of(
    changes: Iterable[Mapping[str, Any]], *, metrics: Sequence[str] = (), table: str | None = None
) -> list[Mapping[str, Any]]:
    """The changes in what `metrics`, or the rows of `table`, count."""
    return [c for c in changes if table in c["tables"] or set(metrics) & set(c["metrics"])]
