"""Missing days and changed counts (ADR-0043), on hand-written days."""

import datetime as dt
from pathlib import Path

import duckdb
import pytest
import yaml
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


# --- what is looked into once rows are missing (ADR-0046) ---------------------

LOOKS = [
    {"what": "kinds of rows", "column": "kind", "of": "part"},
    {"what": "units", "column": "unit", "of": "rows"},
    {"what": "country", "column": "country", "of": "both"},
]


def looked(*others, unit="a"):
    """What is found for 20 days on which `unit` sells in DE, but not on days 5 to 7. `others` are
    more rows: (day, kind, unit, country).
    """
    rows = [(n, "sale", unit, "DE") for n in range(1, 21) if n not in (5, 6, 7)]
    con = duckdb.connect()
    con.execute("CREATE TABLE events (day DATE, kind TEXT, unit TEXT, country TEXT)")
    rows = [(day(n), *rest) for n, *rest in (*rows, *others)]
    con.executemany("INSERT INTO events VALUES (?, ?, ?, ?)", rows)
    found = gaps.read(con, [KIND | {"look_into": LOOKS}], metrics=["revenue"])
    [gap] = [gap for gap in found if gap.part in (unit, None)]
    return gap


def test_a_gap_says_what_else_came_on_its_days():
    gap = looked(
        *[(n, "visit", "a", "DE") for n in (5, 6, 7)],
        *[(n, "call", "a", "DE") for n in (*range(1, 7), *range(9, 21))],  # not on days 7 and 8
        (6, "credit", "a", "DE"),  # on one of the three days, and on no other day
        (4, "refund", "a", "DE"),  # only on the day before
        (1, "sale", "a", "FR"),
        *[(n, "sale", "b", "US") for n in (5, 6, 7)],
        (6, "sale", "c", "US"),
        (3, "sale", "d", "US"),
    )
    assert gap.part == "a"
    assert gap.looked == (
        (
            "Other kinds of rows of a came every day: visit; "
            "only on some days, though otherwise nearly daily: call; "
            "on some days, and not daily otherwise: credit; not at all: refund."
        ),
        (
            "Sales of other units came every day: b; on some days, and not daily otherwise: c; "
            "not at all: d."
        ),
        "Sales of a are missing for each country that had some: DE, FR.",
    )
    [one] = gaps.warnings([gap], [])
    assert all(text in one["message"] for text in gap.looked)
    assert "uncertified and read from events" in one["message"]
    assert "only in the logs of the load" in one["message"]


@pytest.mark.parametrize(("when", "named"), [(14, True), (15, False)])
def test_only_what_came_within_seven_days_is_named(when, named):
    """Day 14 is 7 days after the gap's last day, day 15 is 8."""
    assert ("refund" in "".join(looked((when, "refund", "a", "DE")).looked)) is named


def test_rows_missing_everywhere_are_not_split_by_part():
    gap = looked((6, "visit", "b", "DE"))
    assert gap.part is None
    assert gap.looked == (
        "Other kinds of rows came on some days, and not daily otherwise: visit.",
        "Sales are missing for each country that had some: DE.",
    )


def test_a_name_with_a_quote_is_only_a_value():
    gap = looked((6, "sale", "b", "US"), unit="O'Neil")
    assert gap.part == "O'Neil"
    assert gap.looked[0] == "Sales of other units came on some days, and not daily otherwise: b."


ABOUT_HALF = "came every day, fewer a day than usual but at least half, which can be chance."


@pytest.mark.parametrize("after", [0, 1])
@pytest.mark.parametrize(
    ("clicks", "expected"),
    [
        ([0, 0, 0], "none came."),
        ([9, 0, 9], "none came on some of these days."),
        ([1, 1, 1], "came every day, but less than half as many a day as usual."),
        ([1, 1, 4], ABOUT_HALF),  # 2 a day
        ([4, 4, 3], ABOUT_HALF),
        ([4, 4, 4], "came every day, no fewer a day than usual."),
        ([2, 0], "none came on some of these days. The table doesn't have all of these days."),
        ([], "not known, the table has no data for these days."),
    ],
)
def test_a_gap_says_whether_another_kind_fell_too(clicks, expected, after):
    """4 a day is usual: each day around has 4, but for the one after the gap, which has
    `after`. Fewer than three numbers: the clicks' table ends then."""
    con = duckdb.connect()
    con.execute("CREATE TABLE events (day DATE, kind TEXT, unit TEXT)")
    con.execute("CREATE TABLE pages (day DATE, unit TEXT)")
    for n in range(1, 21):
        if n not in (5, 6, 7):
            con.execute("INSERT INTO events VALUES (?, 'sale', 'a')", [day(n)])
        con.execute("INSERT INTO events VALUES (?, 'sale', 'b')", [day(n)])
        if n >= 5 + len(clicks) and len(clicks) < 3:
            continue
        count = clicks[n - 5] if n in (5, 6, 7) else after if n == 8 else 4
        # Another unit's clicks don't count.
        con.executemany(
            "INSERT INTO pages VALUES (?, ?)", [(day(n), "a")] * count + [(day(n), "b")]
        )
    other = KIND | {"name": "clicks", "tables": ["pages"], "rows": "true", "metrics": ["clicks"]}
    [gap] = gaps.read(con, [KIND | {"look_into": [{"kind": "clicks"}]}, other], metrics=["revenue"])
    assert gap.looked == (f"Clicks of a in pages: {expected}",)


BROKEN = [
    {"what": "plan", "column": "no_such_column", "of": "both"},
    {"kind": "click"},
    {"what": "units", "column": "unit", "of": "parts"},
]


def test_a_check_that_fails_leaves_the_gap_and_the_others():
    con = duckdb.connect()
    con.execute("CREATE TABLE events (day DATE, kind TEXT, unit TEXT)")
    for n in (1, 2, 3, 4, 8, 9):
        con.execute("INSERT INTO events VALUES (?, 'sale', 'a')", [day(n)])
    good = {"what": "unit", "column": "unit", "of": "both"}
    [gap] = gaps.read(con, [KIND | {"look_into": [*BROKEN, good]}], metrics=["revenue"])
    assert (gap.first, gap.last) == (day(5), day(7))
    assert gap.looked == (
        "Couldn't look into: plan.",
        "Couldn't look into: click.",
        "Couldn't look into: units.",
        "Sales are missing for each unit that had some: a.",
    )


def test_wrong_checks_and_names_used_twice_are_found():
    assert gaps.problems([KIND | {"look_into": [*LOOKS, {"kind": "sales"}]}]) == []
    wrong = gaps.problems([KIND | {"look_into": BROKEN[1:]}, KIND])
    assert wrong[0] == "sales is there twice" and len(wrong) == 3


@pytest.mark.parametrize("source", sorted(Path("deployments").glob("*/source.yaml")), ids=str)
def test_the_checks_of_each_deployment_can_run(source):
    assert gaps.problems(yaml.safe_load(source.read_text())["daily_rows"]) == []
