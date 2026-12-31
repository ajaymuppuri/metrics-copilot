"""Days without rows that probably never arrived, and changes in what is counted (ADR-0043).

Which kinds of rows come nearly every day, and which counts changed, is in the deployment's
source.yaml (`daily_rows`, `counting_changes`).
"""

import datetime as dt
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


class Gap(NamedTuple):
    name: str  # the rows, in words
    table: str
    part: str | None  # of the business, None for all of it
    first: dt.date
    last: dt.date


def read(
    con: duckdb.DuckDBPyConnection,
    daily_rows: Iterable[Mapping[str, Any]],
    *,
    metrics: Sequence[str] = (),
    table: str | None = None,
) -> list[Gap]:
    """The gaps behind `metrics`, or in `table`."""
    found = []
    for kind in daily_rows:
        if table not in kind["tables"] and not set(metrics) & set(kind["metrics"]):
            continue
        looked_at = kind["tables"][0]
        sql = FIND.format(**{**kind, "table": looked_at, "days": DAYS})
        rows = con.execute(sql).fetchall()
        everywhere = [(first, last) for part, first, last in rows if part is None]
        for part, first, last in rows:
            # Said once if they are missing everywhere.
            if part is None or not any(a <= first and last <= b for a, b in everywhere):
                found.append(Gap(kind["name"], looked_at, part, first, last))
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
                "they otherwise come nearly every day. The rows are probably missing: don't call "
                "it zero or a fall. A number of these days is too low"
                + (f", unless it leaves out {gap.part}." if gap.part else ".")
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


def changes_of(
    changes: Iterable[Mapping[str, Any]], *, metrics: Sequence[str] = (), table: str | None = None
) -> list[Mapping[str, Any]]:
    """The changes in what `metrics`, or the rows of `table`, count."""
    return [c for c in changes if table in c["tables"] or set(metrics) & set(c["metrics"])]
