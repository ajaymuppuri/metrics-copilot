"""What the platform's own data checks say about the tables behind a number (ADR-0037).

The platform checks its tables at every load and keeps each result in one table of the lake, with
the days it covers. A later result counts only for the days it covers.
"""

import calendar
import datetime as dt
from collections.abc import Sequence

import duckdb

FAILED = "check_failed"  # the error of a number that is held back
UNREADABLE = "checks_unreadable"  # the error when the results are there but can't be read
FIRST, LAST = dt.date.min, dt.date.max - dt.timedelta(days=1)  # of an open period
# Neither pass nor fail: the check didn't run, so an earlier result still stands.
NO_VERDICT = ("skipped", "error")
# A result holds from one of its own ends to the next, so looking at those days is enough.
LATEST = """
WITH results AS (
    SELECT table_name, check_name, status, run_at,
        coalesce(from_day, DATE '0001-01-01') AS from_day,
        coalesce(before_day, DATE '9999-12-31') AS before_day
    FROM {results} WHERE list_contains($tables, table_name)
    QUALIFY row_number() OVER (
        PARTITION BY table_name, check_name, from_day, before_day, list_contains($none, status)
        ORDER BY run_at DESC
    ) = 1
),
days AS (
    SELECT $start AS day
    UNION SELECT from_day FROM results WHERE from_day BETWEEN $start AND $end
    UNION SELECT before_day FROM results WHERE before_day BETWEEN $start AND $end
),
spans AS (SELECT day, lead(day, 1, $end + 1) OVER (ORDER BY day) - 1 AS until FROM days),
-- A table without any result on a day keeps one row for it, without a check.
latest AS (
    SELECT asked.table_name, check_name, day, until, arg_max(status, run_at) AS newest,
        arg_max(status, run_at) FILTER (NOT list_contains($none, status)) AS verdict
    FROM spans CROSS JOIN (SELECT unnest($tables) AS table_name) AS asked
    LEFT JOIN results
        ON results.table_name = asked.table_name AND day >= from_day AND day < before_day
    GROUP BY ALL
)
SELECT table_name, check_name, verdict, newest, min(day)::DATE, max(until)::DATE
FROM latest GROUP BY ALL ORDER BY ALL
"""


def read(
    con: duckdb.DuckDBPyConnection,
    results: str,
    tables: Sequence[str],
    start: dt.date | None = None,
    end: dt.date | None = None,
) -> tuple[dict[str, dict[str, tuple[dt.date, dt.date]]], list[str]]:
    """The checks that failed for the days from `start` to `end`, by table, each with the first and
    last day that failed, and the tables that nobody can vouch for: a day without a result, or a
    check that didn't run.
    """
    values = {
        "tables": list(tables),
        "none": list(NO_VERDICT),
        "start": start or FIRST,
        "end": min(end or LAST, LAST),
    }
    try:
        rows = con.execute(LATEST.format(results=results), values).fetchall()
    except duckdb.CatalogException:  # a lake from before the platform kept them
        return {}, list(tables)
    failed: dict[str, dict[str, tuple[dt.date, dt.date]]] = {}
    for table, check, verdict, _, first, last in rows:
        if verdict == "fail":
            days = failed.setdefault(table, {}).get(check, (first, last))
            failed[table][check] = min(first, days[0]), max(last, days[1])
    unsure = {table for table, _, _, newest, *_ in rows if newest in (None, *NO_VERDICT)}
    return failed, [table for table in tables if table in unsure]


def whole_periods(
    start: dt.date | None, end: dt.date | None, group_by: object
) -> tuple[dt.date | None, dt.date | None]:
    """The days behind a metric query's numbers: by month, say, the platform adds up whole months,
    also those that `start` and `end` are in the middle of.
    """
    # Anywhere in it: the platform takes a grain in several notations, and a list as text too.
    grouped = str(group_by).lower()
    if end and end.year == LAST.year:  # no days after it to widen to
        end = None
    firsts, lasts = [start], [end]
    if "week" in grouped:  # Monday to Sunday
        firsts.append(start and start - dt.timedelta(days=start.weekday()))
        lasts.append(end and end + dt.timedelta(days=6 - end.weekday()))
    for grain, months in (("month", 1), ("quarter", 3), ("year", 12)):
        if grain in grouped:
            firsts.append(start and start.replace(month=_first(start, months), day=1))
            lasts.append(end and _last_day(end.year, _first(end, months) + months - 1))
    return start and min(firsts), end and max(lasts)


def _first(day: dt.date, months: int) -> int:
    return (day.month - 1) // months * months + 1


def _last_day(year: int, month: int) -> dt.date:
    return dt.date(year, month, calendar.monthrange(year, month)[1])


def refusal(failed: dict[str, dict[str, tuple[dt.date, dt.date]]]) -> str:
    checks = "; ".join(
        f"{table}: {check} ({_days(*days)})"
        for table, found in failed.items()
        for check, days in found.items()
    )
    return (
        f"The latest data check failed for {checks}. The numbers of these days may be wrong, so "
        "they are held back. Tell the user that, and which check failed. Don't get the number "
        "another way, also not from another table. The data team has to repair it."
    )


def _days(first: dt.date, last: dt.date) -> str:
    """The failed days among those asked about."""
    if first == last:
        return str(first)
    since = "" if first == FIRST else f"from {first}"
    until = "" if last == LAST else f"until {last}"
    return " ".join(filter(None, (since, until))) or "all days"
