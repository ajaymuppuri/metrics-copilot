"""Days without rows that probably never arrived, and changes in what is counted (ADR-0043).

Which kinds of rows come nearly every day, and which counts changed, is in the deployment's
source.yaml (`daily_rows`, `counting_changes`). So is what to look into once rows are missing
(`look_into`, ADR-0046).
"""

import datetime as dt
import re
from collections.abc import Iterable, Mapping, Sequence
from statistics import mean, median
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
SPLITS = ("part", "rows", "both")
ODD = 1  # so many days around without a row still count as daily: the gap can be a day wider there
AROUND = 7  # days before and after
LOOK = """
SELECT {column}::VARCHAR,
    count(DISTINCT {day}) FILTER ({day} BETWEEN $first AND $last),
    count(DISTINCT {day}) FILTER ({day} NOT BETWEEN $first AND $last)
        >= (SELECT greatest(count(DISTINCT {day}) - {odd}, 1) FROM {table}
            WHERE {day} BETWEEN $first::DATE - {around} AND $last::DATE + {around}
                AND {day} NOT BETWEEN $first AND $last)
FROM {table}
WHERE {day} BETWEEN $first::DATE - {around} AND $last::DATE + {around}
    AND {column} IS NOT NULL AND {which}
GROUP BY ALL ORDER BY ALL
"""
# How many of another kind came on each day of the gap and around it, of the days its table covers.
OTHER = """
WITH days AS (
    SELECT unnest(generate_series(
        greatest($first::DATE - {around}, min({day})), least($last::DATE + {around}, max({day})),
        INTERVAL 1 DAY
    ))::DATE AS on_day FROM {table}
)
SELECT on_day, (SELECT count(*) FROM {table} WHERE {day} = days.on_day AND {which}) FROM days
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


def problems(daily_rows: Iterable[Mapping[str, Any]]) -> list[str]:
    """What is wrong in `daily_rows`: names used twice, and checks that can't run."""
    kinds = list(daily_rows)
    names = [kind["name"] for kind in kinds]
    found = [f"{name} is there twice" for name in sorted({n for n in names if names.count(n) > 1})]
    for kind in kinds:
        for look in kind.get("look_into", ()):
            other = look.keys() == {"kind"} and look["kind"] in names
            split = look.keys() == {"what", "column", "of"} and look["of"] in SPLITS
            if not other and not split:
                found.append(f"{kind['name']} has a check that can't run: {look}")
    return found


def _sentence(text: str) -> str:
    return f"{text[0].upper()}{text[1:].removesuffix('.')}."


def _other(con: duckdb.DuckDBPyConnection, kind: Mapping[str, Any], gap: Gap) -> str | None:
    """Whether another kind of row also fell on the days of `gap`, in the same part."""
    which, given = f"({kind['rows']})", {"first": gap.first, "last": gap.last}
    if gap.part is not None:
        which += f" AND {kind['part']} = $part"
        given["part"] = gap.part
    table = kind["tables"][0]
    sql = OTHER.format(day=kind["day"], table=table, around=AROUND, which=which)
    counts = con.execute(sql, given).fetchall()
    here = [n for day, n in counts if gap.first <= day <= gap.last]
    around = [n for day, n in counts if not gap.first <= day <= gap.last]
    if sum(n > 0 for n in around) < max(len(around) - ODD, 1):
        return None  # it has days without one anyway: that says nothing
    usual = median(around)
    days = (gap.last - gap.first).days + 1
    if not here:
        how = "not known, the table has no data for these days"
    elif not any(here):
        how = "none came"
    elif not all(here):
        how = "none came on some of these days"
    elif mean(here) < usual / 2:
        how = "came every day, but less than half as many a day as usual"
    elif mean(here) < usual:
        how = "came every day, fewer a day than usual but at least half, which can be chance"
    else:
        how = "came every day, no fewer a day than usual"
    if 0 < len(here) < days:
        how += ". The table doesn't have all of these days"
    whose = f" of {gap.part}" if gap.part else ""
    return _sentence(f"{kind['name']}{whose} in {table}: {how}")


def _split(
    con: duckdb.DuckDBPyConnection, kind: Mapping[str, Any], look: Mapping[str, str], gap: Gap
) -> str | None:
    """Which values of a column still came on the days of `gap`. `of` says in which rows: the
    `part`'s other rows, the same `rows` in other parts, or `both`, the missing rows themselves.
    """
    of, what = look["of"], look["what"]
    if of not in SPLITS:
        raise KeyError(of)
    if of == "rows" and gap.part is None:
        return None  # they are missing in every part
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
        odd=ODD,
        which=" AND ".join(which),
    )
    rows = con.execute(sql, given).fetchall()
    if not rows:
        return None
    whose = f" of {gap.part}" if gap.part else ""
    if of == "both":  # none of them came, or it would be no gap
        names = ", ".join(name for name, *_ in rows)
        return _sentence(f"{gap.name}{whose} are missing for each {what} that had some: {names}")
    days = (gap.last - gap.first).days + 1
    some, rare = (
        "only on some days, though otherwise nearly daily",
        "on some days, and not daily otherwise",
    )
    groups = {"every day": [], some: [], rare: [], "not at all": []}
    for name, count, daily in rows:
        how = "every day" if count == days else (some if daily else rare) if count else "not at all"
        groups[how].append(name)
    title = f"other {what}{whose}" if of == "part" else f"{gap.name} of other {what}"
    said = "; ".join(f"{how}: {', '.join(names)}" for how, names in groups.items() if names)
    return _sentence(f"{title} came {said}")


def look(
    con: duckdb.DuckDBPyConnection, kinds: Sequence[Mapping[str, Any]], kind: Mapping, gap: Gap
) -> tuple[str, ...]:
    """What the `look_into` of the gap's `kind` finds, a sentence each. `kinds` are all.

    It never says how many came: a count would be an uncertified number beside a certified one.
    """
    found = []
    for check in kind.get("look_into", ()):
        try:
            if "kind" in check:
                other = {k["name"]: k for k in kinds}[check["kind"]]
                said = _other(con, other, gap)
            else:
                said = _split(con, kind, check, gap)
        except (duckdb.Error, KeyError):  # the gap and the other checks are still said
            said = f"Couldn't look into: {check.get('what') or check.get('kind')}."
        if said:
            found.append(said)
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
    kinds = list(daily_rows)
    for kind in kinds:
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
                found.append(gap._replace(looked=look(con, kinds, kind, gap)))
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
                    " What came on these days, of what otherwise came within "
                    f"{AROUND} days of them (what is rare can be missing by chance): "
                    f"{' '.join(gap.looked)} Say in a sentence or two how "
                    f"far the gap goes, that this is uncertified and read from {gap.table} or the "
                    "table named with it. Why the rows are missing can't be seen "
                    "here, only in the logs of the load."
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
