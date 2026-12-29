"""Checks a result before Claude gets it (ADR-0036): does the data cover the period asked about, is
it recent, and is the result empty or cut off?

They look at the days and the shape of a result. Whether a number is right they can't tell: nothing
is calculated again here.
"""

import datetime as dt
from collections.abc import Iterable, Mapping
from typing import Any

from copilot.verdicts import whole_periods

GRAINS = ("day", "week", "month", "quarter", "year")


def warnings(
    payload: Mapping[str, Any],
    last: Mapping[str, str | None],
    *,
    first: Mapping[str, str | None] | None = None,
    start: object = None,
    end: object = None,
    group_by: object = None,
    stale_after: Mapping[str, int] | None = None,
    unchecked: Iterable[str] = (),
    today: dt.date | None = None,
) -> list[dict[str, str]]:
    """What Claude has to say about a result, each with a `code` and a `message`.

    `last` and `first` are the days the tables behind it end and start on, `start` and `end` the
    period asked about, `group_by` what the metric query is grouped by, `stale_after` how many days a
    table may lag behind, and `unchecked` the tables without a result of the platform's own checks (`copilot.verdicts`).
    """
    today = today or dt.date.today()
    start, end = date_of(start), date_of(end)
    asked = [day for day in (start, end) if day]  # with one date, the other side is open
    found = []

    def warn(code: str, message: str) -> None:
        found.append({"code": code, "message": message})

    # By month, say, the numbers are of whole months, so also of days nobody asked about.
    grain = _grain(group_by)
    whole_start, whole_end = whole_periods(start, end, grain)
    # Only if the data has such days.
    begins = min(filter(None, map(date_of, (first or {}).values())), default=dt.date.min)
    ends = max(filter(None, map(date_of, last.values())), default=dt.date.max)
    since = max(whole_start, begins) if start else None
    until = min(whole_end, ends) if whole_end else None
    before = since and since < start and ends >= whole_start
    after = until and until > end and begins <= whole_end
    if before or after:
        days = f"from {since} " if since else ""
        days += f"until {until}" if until else ""
        warn(
            "more_days_than_asked",
            f"By {grain}, the numbers are of whole {grain}s, {days.strip()}, and not only of the "
            "days asked for. For those alone, ask without the grouping, or by day.",
        )
    for table, day in (first or {}).items():
        if asked and (day := date_of(day)) and min(asked) < day:
            warn(
                "starts_before_data",
                f"The period starts earlier, but {table} has no data before {day}.",
            )
    for table, day in last.items():
        if not (day := date_of(day)):
            continue
        if asked and max(asked) > day:
            warn(
                "ends_after_data", f"The period goes further, but {table} has no data after {day}."
            )
        if day >= today and (whole_end is None or whole_end >= today):
            warn("day_not_over", f"{table} includes {day}, which isn't over: that day can grow.")
        # A period that ended before the data does is complete, however old the data is.
        lag = (today - day).days
        if lag > (stale_after or {}).get(table, lag) and (whole_end is None or whole_end > day):
            warn("data_is_old", f"{table} ends on {day}, {lag} days ago: a load may be missing.")
    for table in unchecked:
        warn(
            "not_checked",
            f"The data checks of {table} have no result for this, so nobody has confirmed it.",
        )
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


def _grain(group_by: object) -> str | None:
    """The finest one, which the platform goes by."""
    if isinstance(group_by, list) and "metric_time" in group_by:  # without a grain: by day
        return "day"
    grouped = str(group_by).lower()
    if "metric_time" not in grouped:
        return None
    return next((grain for grain in GRAINS if grain in grouped), None)


def _nothing(payload: Mapping[str, Any]) -> bool:
    if "variants" in payload:  # an A/B test
        return not payload["variants"]
    return all(value is None for row in payload["rows"] for value in row)


def date_of(value: object) -> dt.date | None:
    try:
        return dt.date.fromisoformat(value[:10]) if isinstance(value, str) else None
    except ValueError:  # the platform says what is wrong with it
        return None
