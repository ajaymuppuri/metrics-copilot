"""Checks a result before Claude gets it (ADR-0036): does the data cover the period asked about, is
it recent, and is the result empty or cut off?

They look at the days and the shape of a result. Whether a number is right they can't tell: nothing
is calculated again here.
"""

import datetime as dt
from collections.abc import Mapping
from typing import Any


def warnings(
    payload: Mapping[str, Any],
    last: Mapping[str, str | None],
    *,
    first: Mapping[str, str | None] | None = None,
    start: object = None,
    end: object = None,
    stale_after: Mapping[str, int] | None = None,
    today: dt.date | None = None,
) -> list[dict[str, str]]:
    """What Claude has to say about a result, each with a `code` and a `message`.

    `last` and `first` are the days the tables behind it end and start on, `start` and `end` the
    period asked about, and `stale_after` how many days a table may lag behind.
    """
    today = today or dt.date.today()
    start, end = _day(start), _day(end)
    asked = [day for day in (start, end) if day]  # with one date, the other side is open
    found = []

    def warn(code: str, message: str) -> None:
        found.append({"code": code, "message": message})

    for table, day in (first or {}).items():
        if asked and (day := _day(day)) and min(asked) < day:
            warn(
                "starts_before_data",
                f"The period starts earlier, but {table} has no data before {day}.",
            )
    for table, day in last.items():
        if not (day := _day(day)):
            continue
        if asked and max(asked) > day:
            warn(
                "ends_after_data", f"The period goes further, but {table} has no data after {day}."
            )
        if day >= today and (end is None or end >= today):
            warn("day_not_over", f"{table} includes {day}, which isn't over: that day can grow.")
        # A period that ended before the data does is complete, however old the data is.
        lag = (today - day).days
        if lag > (stale_after or {}).get(table, lag) and (end is None or end > day):
            warn("data_is_old", f"{table} ends on {day}, {lag} days ago: a load may be missing.")
    if _nothing(payload):
        warn(
            "nothing_found",
            "No data matches this. For days the data covers, a sum or count can then be zero, or a "
            "filter has a value that doesn't exist.",
        )
    if payload.get("truncated"):
        shown = len(payload["rows"])
        warn(
            "cut_off",
            f"These are only the first {shown} rows, so a total or count of them is incomplete.",
        )
    return found


def _nothing(payload: Mapping[str, Any]) -> bool:
    if "variants" in payload:  # an A/B test
        return not payload["variants"]
    return all(value is None for row in payload["rows"] for value in row)


def _day(value: object) -> dt.date | None:
    try:
        return dt.date.fromisoformat(value[:10]) if isinstance(value, str) else None
    except ValueError:  # the platform says what is wrong with it
        return None
