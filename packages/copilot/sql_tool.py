"""Runs a checked SQL query on the lake, read-only, and labels the result uncertified (ADR-0033).

The guard (`copilot.sql_guard`) says whether a query may run. The connection protects the lake on
its own as well: it runs a SELECT only, on a read-only lake, with no access to other files, and with
its settings locked.
"""

import datetime as dt
import json
import threading
from collections.abc import Callable, Iterable
from decimal import Decimal
from pathlib import Path
from typing import Any

import duckdb

from copilot import gaps, verdicts
from copilot.sql_guard import CATALOG, SqlError, check

ROWS = 200
SECONDS = 10.0
COLUMNS = 100
# The errors of a query that wasn't turned down by a rule.
FAILURES = ("lake_missing", "query_failed", "timeout", "too_many_columns")
CHARACTERS = 40_000  # of the rows: Claude Code keeps back a result of over 50,000


def run_sql(
    sql: str,
    data_dir: Path,
    tables: dict[str, dict],
    started: Callable[[str], None] | None = None,
    check_results: str | None = None,
    daily_rows: Iterable[dict] = (),
) -> dict:
    """The rows `sql` gives, of the lake in `data_dir`. `tables` has the `columns` of each table
    that may be read, with their descriptions. Raises SqlError. `started` is told DuckDB's version
    right before it runs `sql`, and never if it doesn't. With `check_results`, the table that has
    them, a table that failed one is refused, and `unchecked` lists the table if nobody checked it.
    `gaps` has those of the table, by `daily_rows` (`copilot.gaps`).
    """
    table, read = check(sql, {name: table["columns"] for name, table in tables.items()})
    con = connect(data_dir)
    # One limit for both queries. An interrupt before a query starts would be lost, so it repeats.
    done, late = threading.Event(), threading.Event()

    def stop() -> None:
        wait = SECONDS
        while not done.wait(wait):
            late.set()
            con.interrupt()
            wait = 0.05

    timer = threading.Thread(target=stop, daemon=True)
    timer.start()
    try:
        _one_select(con, sql)
        up_to = _up_to(con, table)
        failed, unchecked = {}, []
        if check_results:
            failed, unchecked = verdicts.read(con, check_results, [table])
        if failed:
            raise SqlError(verdicts.FAILED, verdicts.refusal(failed))
        try:
            missing = gaps.read(con, daily_rows, table=table)
        except duckdb.Error as error:
            missing = str(error)  # it only warns, so the rows are given all the same
        if started:
            started(con.execute("SELECT version()").fetchone()[0])
        cursor = con.execute(sql)
        columns = [column[0] for column in cursor.description]
        if len(columns) > COLUMNS:
            raise SqlError("too_many_columns", f"A result has at most {COLUMNS} columns.")
        rows = [[_json(value) for value in row] for row in cursor.fetchmany(ROWS + 1)]
    except duckdb.Error as error:
        if late.is_set():
            message = f"The query took longer than {SECONDS:g} seconds. Ask for fewer rows."
            raise SqlError("timeout", message) from None
        raise SqlError("query_failed", str(error)) from None
    finally:
        done.set()
        timer.join()
        con.close()
    shown, characters = [], 0
    for row in rows[:ROWS]:
        characters += len(json.dumps(row, ensure_ascii=False))
        if characters > CHARACTERS:
            break
        shown.append(row)
    return {
        "source": {"certified": False, "label": "uncertified", "tables": [table]},
        "data_up_to": {table: up_to},
        "column_definitions": {name: tables[table]["columns"][name] for name in sorted(read)},
        "sql": sql,
        "columns": columns,
        "rows": shown,
        "truncated": len(rows) > len(shown),
        "gaps": missing,
    } | ({"unchecked": unchecked} if check_results else {})


def connect(data_dir: Path) -> duckdb.DuckDBPyConnection:
    """The lake, read-only and locked, as the platform's own server opens it."""
    catalog = data_dir / "catalog.sqlite"
    if not catalog.exists():
        raise SqlError("lake_missing", f"There is no lake at {data_dir}. Run `make connect`.")
    # Both spellings of the folder: on macOS /var is a link to /private/var.
    folders = sorted({f"{data_dir}/", f"{data_dir.resolve()}/"})
    con = duckdb.connect()
    try:
        con.execute(f"ATTACH {_text(f'ducklake:sqlite:{catalog}')} AS {CATALOG} (READ_ONLY)")
        con.execute(f"USE {CATALOG}")
        con.execute(f"SET allowed_directories = [{', '.join(map(_text, folders))}]")
        con.execute("SET enable_external_access = false")
        con.execute("SET lock_configuration = true")
    except duckdb.Error as error:
        con.close()
        raise SqlError("lake_missing", f"Couldn't open the lake: {error}") from None
    return con


def _one_select(con: duckdb.DuckDBPyConnection, sql: str) -> None:
    """The file access that reading the lake needs also allows writing in its folder, with COPY or
    a second ATTACH.
    """
    kinds = [statement.type for statement in con.extract_statements(sql)]
    if kinds != [duckdb.StatementType.SELECT]:
        raise SqlError("not_a_select", "Only one SELECT can run.")


def _up_to(con: duckdb.DuckDBPyConnection, table: str) -> str | None:
    """The latest day in `table` (ADR-0030), or None if it doesn't have exactly one date column."""
    columns = con.execute(f"DESCRIBE {table}").fetchall()
    days = [name for name, kind, *_ in columns if kind == "DATE"]
    if len(days) != 1:
        return None
    [day] = con.execute(f'SELECT max("{days[0]}") FROM {table}').fetchone()
    return _json(day)


def _text(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def _json(value: Any) -> Any:
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, dt.date):  # a datetime too
        return value.isoformat()
    return value
