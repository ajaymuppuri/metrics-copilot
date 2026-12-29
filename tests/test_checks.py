"""The checks on a result (ADR-0036), on hand-written results."""

import datetime as dt

import pytest
from copilot.checks import warnings

TODAY = dt.date(2026, 12, 29)
ROWS = {"rows": [["2026-12-01", 5.0]], "truncated": False}
FIRST = {"m.sales": "2026-11-01"}


def codes(payload=ROWS, last="2026-12-28", limits=None, **asked):
    found = warnings(
        payload,
        {"m.sales": last},
        first=FIRST,
        stale_after={"m.sales": 2} if limits is None else limits,
        today=TODAY,
        **asked,
    )
    assert all(w["message"] for w in found)
    return [w["code"] for w in found]


def test_a_result_that_covers_the_period_has_no_warning():
    assert codes() == []
    assert codes(start="2026-11-01", end="2026-12-28") == []


@pytest.mark.parametrize(
    ("asked", "expected"),
    [
        ({"start": "2026-10-31"}, ["starts_before_data"]),
        ({"end": "2026-12-29"}, ["ends_after_data"]),
        ({"start": "2026-10-01", "end": "2026-12-31"}, ["starts_before_data", "ends_after_data"]),
        # Wholly outside the data, with one date
        ({"start": "2026-12-29"}, ["ends_after_data"]),
        ({"end": "2026-10-31"}, ["starts_before_data"]),
        ({"start": "soon", "end": 5}, []),  # the platform answers that with an error
    ],
)
def test_a_period_beyond_the_data(asked, expected):
    assert codes(**asked) == expected


@pytest.mark.parametrize(
    ("last", "end", "expected"),
    [
        ("2026-12-27", None, []),  # two days ago is allowed
        ("2026-12-26", None, ["data_is_old"]),
        ("2026-12-26", "2026-12-26", []),  # the period is over, and covered
        ("2026-12-26", "2026-12-28", ["ends_after_data", "data_is_old"]),
        (None, None, []),
    ],
)
def test_old_data(last, end, expected):
    assert codes(last=last, end=end) == expected
    assert "data_is_old" not in codes(last=last, end=end, limits={})


@pytest.mark.parametrize(
    ("end", "expected"),
    [(None, ["day_not_over"]), ("2026-12-29", ["day_not_over"]), ("2026-12-28", [])],
)
def test_a_day_that_is_not_over(end, expected):
    assert codes(last="2026-12-29", end=end) == expected


@pytest.mark.parametrize(
    ("payload", "expected"),
    [
        ({"rows": []}, ["nothing_found"]),
        ({"rows": [[None, None]]}, ["nothing_found"]),
        ({"rows": [[None, 0.0]]}, []),  # a zero is a number
        ({"variants": []}, ["nothing_found"]),
        ({"variants": [{"variant": "control"}]}, []),
        ({"rows": [[1], [2]], "truncated": True}, ["cut_off"]),
    ],
)
def test_an_empty_or_cut_off_result(payload, expected):
    assert codes(payload) == expected


def test_each_table_is_checked_on_its_own():
    last = {"m.sales": "2026-12-20", "m.visits": "2026-11-04"}
    [found] = warnings(ROWS, last, stale_after={"m.sales": 2}, today=TODAY)
    assert found["code"] == "data_is_old"
    assert "m.sales ends on 2026-12-20, 9 days ago" in found["message"]


@pytest.mark.parametrize(
    ("grain", "days"),
    [
        ("week", "from 2026-11-09 until 2026-11-15"),
        ("month", "from 2026-11-01 until 2026-11-30"),
        ("quarter", "from 2026-11-01 until 2026-12-28"),
        ("year", "from 2026-11-01 until 2026-12-28"),
    ],
)
def test_whole_periods_have_more_days_than_asked(grain, days):
    asked = {"start": "2026-11-10", "end": "2026-11-12", "group_by": [f"metric_time__{grain}"]}
    [found] = warnings(ROWS, {"m.sales": "2026-12-28"}, first=FIRST, today=TODAY, **asked)
    assert found["code"] == "more_days_than_asked"
    assert f"whole {grain}s, {days}, and" in found["message"]


@pytest.mark.parametrize(
    ("start", "end", "group_by", "expected"),
    [
        ("2026-11-10", "2026-11-12", None, []),
        ("2026-11-10", "2026-11-12", ["metric_time__day"], []),
        ("2026-11-10", "2026-11-12", ["metric_time__month", "metric_time__day"], []),
        ("2026-11-10", "2026-11-12", ["metric_time__month", "metric_time"], []),
        ("2026-11-10", "2026-11-12", ["revenue__country_code"], []),
        ("2026-11-01", "2026-11-30", ["metric_time__month"], []),
        ("2026-11-10", None, ["metric_time__month"], ["more_days_than_asked"]),
        (None, "2026-11-12", ["metric_time__month"], ["more_days_than_asked"]),
        # The data has no more days than asked for.
        ("2026-12-01", "2026-12-28", ["metric_time__month"], []),
        ("2026-11-01", "2026-11-30", ["metric_time__year"], ["more_days_than_asked"]),
        ("2026-11-01", "2026-12-28", ["metric_time__year"], []),
        ("2026-10-10", "2026-10-12", ["metric_time__month"], ["starts_before_data"]),
    ],
)
def test_only_days_that_are_really_added_are_a_warning(start, end, group_by, expected):
    assert codes(start=start, end=end, group_by=group_by) == expected


def test_today_can_be_among_the_added_days():
    asked = {"start": "2026-12-01", "end": "2026-12-12", "group_by": ["metric_time__month"]}
    assert codes(last="2026-12-29", **asked) == ["more_days_than_asked", "day_not_over"]
