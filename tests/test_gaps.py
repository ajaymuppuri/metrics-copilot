"""Missing days and changed counts (ADR-0043), on hand-written days."""

import datetime as dt

import duckdb
import pytest
from copilot import gaps

KIND = {
    "name": "sales",
    "tables": ["events", "rollup"],
    "rows": "kind = 'sale'",
    "day": "day",
    "part": "unit",
    "metrics": ["revenue"],
}
START = dt.date(2026, 9, 1)
CHANGE = {
    "since": dt.date(2026, 9, 10),
    "what": "visits count twice.",
    "tables": ["events"],
    "metrics": ["visits"],
}


def day(n):
    return START + dt.timedelta(days=n - 1)


def found(missing, days=20, **asked):
    """The gaps in September's first `days`, where `missing` has the days without a sale by unit.
    Another kind of row comes on every day."""
    con = duckdb.connect()
    con.execute("CREATE TABLE events (day DATE, kind TEXT, unit TEXT)")
    for n in range(1, days + 1):
        rows = [(day(n), "visit", "a")]
        rows += [(day(n), "sale", unit) for unit, without in missing.items() if n not in without]
        con.executemany("INSERT INTO events VALUES (?, ?, ?)", rows)
    result = gaps.read(con, [KIND], **(asked or {"metrics": ["revenue"]}))
    return [(gap.part, gap.first.day, gap.last.day) for gap in result]


@pytest.mark.parametrize(
    ("missing", "expected"),
    [
        ({"a": [], "b": []}, []),
        ({"a": [5, 6], "b": []}, []),  # two days can happen
        ({"a": [5, 6, 7], "b": []}, [("a", 5, 7)]),
        ({"a": [2, 3, 10, 11, 12, 13], "b": []}, [("a", 10, 13)]),
        ({"a": [5, 6, 7, 12, 13, 14], "b": []}, []),  # it is often without one
        ({"a": [5, 6, 7], "b": [5, 6, 7]}, [(None, 5, 7)]),  # said once
        ({"a": [5, 6, 7], "b": [4, 5, 6, 7]}, [(None, 5, 7), ("b", 4, 7)]),
        ({"a": [18, 19, 20], "b": []}, [("a", 18, 20)]),  # up to the table's last day
        ({"a": [18, 19, 20], "b": [18, 19, 20]}, [(None, 18, 20)]),
        ({"a": [1, 2, 3, 4], "b": []}, []),  # it began later
    ],
)
def test_three_days_without_a_row_are_a_gap_where_that_never_happens_otherwise(missing, expected):
    assert found(missing) == expected


def test_only_the_kinds_behind_the_metrics_or_the_table_are_looked_at():
    missing = {"a": [5, 6, 7], "b": []}
    assert found(missing, metrics=["visits"]) == []
    assert found(missing, table="other") == []
    assert found(missing, table="rollup") == [("a", 5, 7)]


def said(spans, changes=(), part="a"):
    gap = gaps.Gap("sales", "events", part, day(5), day(7))
    return [w["code"] for w in gaps.warnings([gap], changes, spans)]


@pytest.mark.parametrize(
    ("spans", "expected"),
    [
        ([(day(1), day(4))], []),
        ([(day(1), day(5))], ["days_missing"]),
        ([(day(7), None)], ["days_missing", "counting_changed"]),
        ([(None, None)], ["days_missing", "counting_changed"]),
        ([(day(8), day(9))], []),
        ([(day(8), day(10))], ["counting_changed"]),
        ([(day(10), day(12))], []),  # all of it is counted the new way
        ([(day(8), day(9)), (day(10), day(12))], ["counting_changed"]),  # one before, one after
    ],
)
def test_a_warning_comes_only_for_the_days_asked_about(spans, expected):
    assert said(spans, [CHANGE]) == expected


def test_a_gap_in_one_part_says_which_numbers_it_does_not_touch():
    [one] = gaps.warnings([gaps.Gap("sales", "events", "a", day(5), day(7))], [])
    assert "no sales of a from 2026-09-05 to 2026-09-07" in one["message"]
    assert one["message"].endswith("unless it leaves out a.")
    [all_] = gaps.warnings([gaps.Gap("sales", "events", None, day(5), day(7))], [])
    assert "no sales at all from" in all_["message"] and "leaves out" not in all_["message"]


def test_a_change_goes_with_its_metrics_and_tables():
    assert gaps.changes_of([CHANGE], metrics=["visits", "revenue"]) == [CHANGE]
    assert gaps.changes_of([CHANGE], table="events") == [CHANGE]
    assert gaps.changes_of([CHANGE], metrics=["revenue"]) == []


@pytest.mark.parametrize(
    ("where", "expected"),
    [
        ("day = '2026-09-05'", (5, 5)),
        ("day BETWEEN '2026-09-05' AND '2026-09-07'", (5, 7)),
        ("t.day >= DATE '2026-09-05' AND (day <= DATE '2026-09-07')", (5, 7)),
        ("day >= '2026-09-05' AND day < '2026-09-08'", (5, 7)),
        ("day > '2026-09-04'", (5, None)),
        ("day < '2026-09-08'", (None, 7)),
        ("unit = 'a'", (None, None)),
        # Not the day itself, or not for the whole query
        ("date_trunc('month', day) = DATE '2026-09-01'", (None, None)),
        ("day IN ('2026-09-05', '2026-09-07')", (None, None)),
        ("day >= '2026-09-05' AND loaded_day < '2026-09-08'", (None, None)),
        ("day < '2026-09-02' OR day > '2026-09-08'", (None, None)),
        ("day >= '2026-09-05'::DATE - 7", (None, None)),
        ("day <> '2026-09-05'", (None, None)),
        ("day = '2026-99-99'", (None, None)),
        ("unit = 'a' -- AND day >= '2026-09-05'", (None, None)),
        ("unit = 'a' /* AND day >= '2026-09-05' */", (None, None)),
    ],
)
def test_the_days_a_query_asks_about(where, expected):
    found = gaps.days_of(f"SELECT count(*) FROM t WHERE {where}", "day")
    assert found == tuple(n and day(n) for n in expected)


def test_another_column_under_the_days_name_says_nothing():
    sql = "SELECT date_trunc('month', day) AS day FROM t GROUP BY ALL HAVING day = '2026-09-01'"
    assert gaps.days_of(sql, "day") == (None, None)
