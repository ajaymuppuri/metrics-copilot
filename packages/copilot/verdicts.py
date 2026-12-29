"""What the platform's own data checks say about the tables behind a number (ADR-0037).

The platform checks its tables at every load and keeps each result in one table of the lake, with
the days it covers. A later result counts only for the days it covers.
"""

import datetime as dt
from collections.abc import Sequence

import duckdb

FAILED = "check_failed"  # the error of a number that is held back
# A result holds from one of its own ends to the next, so looking at those days is enough.
LATEST = """
WITH results AS (
    SELECT table_name, check_name, status, run_at,
        coalesce(from_day, DATE '0001-01-01') AS from_day,
        coalesce(before_day, DATE '9999-12-31') AS before_day
    FROM {results} WHERE list_contains($tables, table_name)
    QUALIFY row_number() OVER (
        PARTITION BY table_name, check_name, from_day, before_day ORDER BY run_at DESC
    ) = 1
),
days AS (
    SELECT $start AS day
    UNION SELECT from_day FROM results WHERE from_day BETWEEN $start AND $end
    UNION SELECT before_day FROM results WHERE before_day BETWEEN $start AND $end
),
latest AS (
    SELECT table_name, check_name, status
    FROM results JOIN days ON day >= from_day AND day < before_day
    QUALIFY row_number() OVER (PARTITION BY table_name, check_name, day ORDER BY run_at DESC) = 1
)
SELECT DISTINCT table_name, check_name, status FROM latest ORDER BY ALL
"""


def read(
    con: duckdb.DuckDBPyConnection,
    results: str,
    tables: Sequence[str],
    start: dt.date | None = None,
    end: dt.date | None = None,
) -> tuple[dict[str, list[str]], list[str]]:
    """The checks that failed for the days from `start` to `end`, by table, and the tables that
    nobody can vouch for: no result, or a check that didn't run.
    """
    values = {
        "tables": list(tables),
        "start": start or dt.date.min,
        "end": end or dt.date.max,
    }
    try:
        rows = con.execute(LATEST.format(results=results), values).fetchall()
    except duckdb.CatalogException:  # a lake from before the platform kept them
        rows = []
    failed: dict[str, list[str]] = {}
    for table, check, status in rows:
        if status == "fail":
            failed.setdefault(table, []).append(check)
    passed = {table for table, _, _ in rows}
    passed -= {table for table, _, status in rows if status not in ("pass", "warn", "fail")}
    return failed, [table for table in tables if table not in passed]


def refusal(failed: dict[str, list[str]]) -> str:
    checks = "; ".join(f"{table}: {', '.join(names)}" for table, names in failed.items())
    return (
        f"The latest data check failed for {checks}. The numbers of this table may be wrong, so "
        "they are held back. Tell the user that, and which check failed. Don't get the number "
        "another way, also not from another table. The data team has to repair it."
    )
