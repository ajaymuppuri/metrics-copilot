"""What the platform's check results say about a table (ADR-0037), on hand-written results."""

import datetime as dt

import duckdb
import pytest
from copilot import verdicts

SALES, VISITS = "m.sales", "m.visits"


def day(number: int) -> dt.date:
    return dt.date(2026, 12, number)


def read(*results, tables=(SALES,), start=None, end=None):
    """`results` are (check, status, from, before), each a build later than the one before it."""
    con = duckdb.connect()
    con.execute(
        "CREATE TABLE results (run_at TIMESTAMP, table_name VARCHAR, check_name VARCHAR, "
        "from_day DATE, before_day DATE, status VARCHAR)"
    )
    for minute, (check, status, *days) in enumerate(results):
        first, before = (day(number) for number in days) if days else (None, None)
        con.execute(
            "INSERT INTO results VALUES (?, ?, ?, ?, ?, ?)",
            [dt.datetime(2026, 12, 29, 8, minute), SALES, check, first, before, status],
        )
    days = [day(number) if number else None for number in (start, end)]
    failed, unchecked = verdicts.read(con, "results", tables, *days)
    return {table: list(checks) for table, checks in failed.items()}, unchecked


def test_the_newest_result_counts():
    assert read(("ids", "pass"), ("raw", "pass")) == ({}, [])
    assert read(("ids", "pass"), ("raw", "pass"), ("raw", "fail")) == ({SALES: ["raw"]}, [])
    assert read(("ids", "pass"), ("raw", "fail"), ("raw", "pass")) == ({}, [])
    assert read(("ids", "warn")) == ({}, [])


@pytest.mark.parametrize(
    ("start", "end", "held"),
    [(None, None, True), (10, 10, True), (1, 10, True), (10, None, True), (None, 10, True)]
    + [(11, 12, False), (1, 9, False), (11, None, False), (None, 9, False)],
)
def test_a_failed_day_holds_back_the_periods_it_is_in(start, end, held):
    results = [("raw", "pass"), ("raw", "fail", 10, 11)]
    failed, unchecked = read(*results, start=start, end=end)
    assert failed == ({SALES: ["raw"]} if held else {})
    assert unchecked == []


def test_a_repaired_day_doesnt_repair_the_others():
    # Every day failed at the last full load, and then one day was built again.
    results = [("raw", "fail"), ("raw", "pass", 10, 11)]
    assert read(*results, start=10, end=10) == ({}, [])
    assert read(*results, start=10, end=11) == ({SALES: ["raw"]}, [])
    assert read(*results, start=9, end=10) == ({SALES: ["raw"]}, [])
    assert read(*results) == ({SALES: ["raw"]}, [])
    assert read(*results, ("raw", "pass")) == ({}, [])


@pytest.mark.parametrize("status", ["skipped", "error"])
def test_a_check_that_didnt_run_vouches_for_nothing(status):
    assert read(("ids", "pass"), ("ids", status)) == ({}, [SALES])
    assert read(("ids", "pass"), ("raw", status)) == ({}, [SALES])


def test_a_day_without_a_result_is_not_vouched_for():
    assert read(("raw", "pass", 10, 12), start=10, end=11) == ({}, [])
    assert read(("raw", "pass", 10, 12), start=10, end=12) == ({}, [SALES])
    assert read(("raw", "pass", 10, 12), start=9, end=11) == ({}, [SALES])
    assert read(("raw", "pass", 10, 12)) == ({}, [SALES])


def test_the_refusal_names_the_failed_days():
    ends = (verdicts.FIRST, verdicts.LAST)
    texts = [
        verdicts.refusal({SALES: {"raw": days}})
        for days in [(day(10), day(10)), (day(10), day(12)), (day(10), ends[1]), ends]
    ]
    for text, says in zip(
        texts,
        ["2026-12-10", "from 2026-12-10 until 2026-12-12", "from 2026-12-10", "all days"],
        strict=True,
    ):
        assert f"m.sales: raw ({says})." in text


@pytest.mark.parametrize(
    ("grain", "first", "last"),
    [
        ("day", (2026, 11, 10), (2026, 11, 12)),
        ("week", (2026, 11, 9), (2026, 11, 15)),
        ("month", (2026, 11, 1), (2026, 11, 30)),
        ("quarter", (2026, 10, 1), (2026, 12, 31)),
        ("year", (2026, 1, 1), (2026, 12, 31)),
    ],
)
def test_a_query_by_month_is_about_whole_months(grain, first, last):
    start, end = dt.date(2026, 11, 10), dt.date(2026, 11, 12)
    grouped = ["revenue__country", f"metric_time__{grain}"]
    whole = dt.date(*first), dt.date(*last)
    assert verdicts.whole_periods(start, end, grouped) == whole
    assert verdicts.whole_periods(start, None, grouped) == (whole[0], None)
    assert verdicts.whole_periods(None, end, grouped) == (None, whole[1])
    assert verdicts.whole_periods(start, end, None) == (start, end)
    assert verdicts.whole_periods(start, dt.date.max, grouped) == (whole[0], None)
    # The platform takes these too.
    for other in (
        str(grouped),
        [f"TimeDimension('metric_time', '{grain}')"],
        [f"Dimension('metric_time').grain('{grain.upper()}')"],
    ):
        assert verdicts.whole_periods(start, end, other) == whole


def test_a_check_that_didnt_run_doesnt_release_a_failed_table():
    assert read(("raw", "fail"), ("raw", "skipped")) == ({SALES: ["raw"]}, [SALES])
    assert read(("raw", "fail"), ("raw", "error", 10, 11)) == ({SALES: ["raw"]}, [SALES])
    assert read(("raw", "fail"), ("raw", "skipped"), ("raw", "pass")) == ({}, [])


def test_a_table_without_results():
    assert read(("ids", "pass"), tables=(SALES, VISITS)) == ({}, [VISITS])
    con = duckdb.connect()  # a lake from before the platform kept them
    assert verdicts.read(con, "checks.test_results", [SALES]) == ({}, [SALES])
