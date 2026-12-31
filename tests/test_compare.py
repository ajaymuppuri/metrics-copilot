"""`compare_periods` on made-up numbers. That it agrees with the platform is tested on the lake."""

import asyncio
import datetime as dt
import json
from types import SimpleNamespace

import pytest
from copilot import compare
from copilot import server as copilot

D = dt.date.fromisoformat
FIRST, LAST = D("2026-11-01"), D("2026-12-31")
BEFORE, AFTER = (D("2026-11-16"), D("2026-11-29")), (D("2026-11-30"), D("2026-12-13"))


def value(part, day):
    """North sells 2 a day, and from 30 November only 1. South sells 3 a day."""
    return (1 if day >= AFTER[0] else 2) if part == "north" else 3


def platform(most=1000, asked=None):
    """The platform's answers, at most `most` rows of each."""

    async def ask(query):
        if asked is not None:
            asked.append(query)
        start, end = D(query["start"]), D(query["end"])
        days = [start + compare.DAY * i for i in range((end - start).days + 1)]
        days = [day for day in days if FIRST <= day <= LAST]
        by = query["group_by"][1:]
        rows = []
        for day in days:
            if not by:
                rows.append([f"{day}T00:00:00", value("north", day) + value("south", day)])
            elif by == ["m__all"]:
                rows.append([f"{day}T00:00:00", "all", value("north", day) + value("south", day)])
            else:
                names = {"m__id": ("1", "2")}.get(by[0], ("north", "south"))
                for part, name in zip(("north", "south"), names, strict=True):
                    rows.append([f"{day}T00:00:00", name, value(part, day)])
        columns = [*query["group_by"], *query["metrics"]]
        return {"columns": columns, "rows": rows[:most], "truncated": len(rows) > most, "sql": "S"}

    return ask


def run(ask, breakdowns=("m__name",), before=BEFORE, after=AFTER, first=FIRST, last=LAST):
    return asyncio.run(compare.compare(ask, "m", breakdowns, before, after, None, first, last))


def test_the_change_is_given_per_part_with_what_is_usual():
    result = run(platform())
    assert result["total"] == {
        "before": 70,
        "after": 56,
        "change": -14,
        "usual_week": [35, 35],
        "weeks": [[28, "below"], [28, "below"]],
    }
    north, south = result["by"]["m__name"]["parts"]
    assert (north["part"], north["change"], north["weeks"][0]) == ("north", -14, [7, "below"])
    assert (south["part"], south["change"], south["weeks"][0]) == ("south", 0, [21, "inside"])
    assert result["usual_weeks"][0] == {"start": "2026-11-02", "end": "2026-11-08"}
    assert len(result["usual_weeks"]) == 4
    assert result["largest_days"]["before"][0] == ["2026-11-16", 5]


def test_a_result_that_is_cut_off_is_asked_for_in_parts():
    asked = []
    assert run(platform(most=10, asked=asked))["by"] == run(platform())["by"]
    assert len(asked) > 2
    with pytest.raises(ValueError, match="One day alone"):
        run(platform(most=1))


def test_a_breakdown_is_left_out_only_for_its_name_and_one_part_is_named():
    result = run(platform(), ["m__copy", "m__id", "m__name", "m__all"])
    # `m__copy` happens to have the values of `m__name`, and is still another split.
    assert list(result["by"]) == ["m__copy", "m__name"]
    assert result["one_part_only"] == {"m__all": "all"}


def test_only_full_weeks_that_the_data_covers_count():
    start = AFTER[0]
    assert [str(a) for a, _ in compare.weeks_before(start, D("2026-11-10"))] == [
        "2026-11-16",
        "2026-11-23",
    ]
    assert compare.weeks_before(start, None) == []
    assert len(compare.weeks_in(AFTER, LAST)) == 2
    assert len(compare.weeks_in(AFTER, D("2026-12-12"))) == 1
    assert compare.weeks_in(AFTER, D("2026-11-01")) == compare.weeks_in(AFTER, None) == []
    one_day = run(platform(), before=(BEFORE[0],) * 2, after=(AFTER[0],) * 2)
    assert one_day["usual_weeks"] == [] and "usual_week" not in one_day["total"]


def metric(name, **properties):
    return {f"metric:{name}": ("metric", name, "", properties)}


NODES = {
    "measure:sum": ("measure", "sum", "", {"agg": "sum", "adds_up": True}),
    "measure:users": ("measure", "users", "", {"agg": "count_distinct", "adds_up": True}),
    "measure:balance": ("measure", "balance", "", {"agg": "sum"}),
    **metric("a", type="simple"),
    **metric("b", type="simple"),
    **metric("users", type="simple"),
    **metric("balance", type="simple"),
    **metric("rate", type="ratio"),
    **metric("running", type="cumulative"),
    **metric("net", type="derived", expr="a - b", unshifted=True),
    **metric("minus", type="derived", expr="-a + net", unshifted=True),
    **metric("times", type="derived", expr="a * b", unshifted=True),
    **metric("half", type="derived", expr="a - 2", unshifted=True),
    **metric("alias", type="derived", expr="a - b_last_week", unshifted=True),
    **metric("of_rate", type="derived", expr="a - rate", unshifted=True),
    **metric("growth", type="derived", expr="a - b"),
}
EDGES = {
    ("metric:a", "uses_measure"): ["measure:sum"],
    ("metric:b", "uses_measure"): ["measure:sum"],
    ("metric:users", "uses_measure"): ["measure:users"],
    ("metric:balance", "uses_measure"): ["measure:balance"],
    ("metric:minus", "uses_metric"): ["metric:a", "metric:net"],
    ("metric:of_rate", "uses_metric"): ["metric:a", "metric:rate"],
    **{
        (f"metric:{name}", "uses_metric"): ["metric:a", "metric:b"]
        for name in ("rate", "net", "times", "half", "alias", "growth")
    },
}


def test_only_sums_and_what_adds_and_subtracts_them_can_be_added_up():
    metrics = [node for node in NODES if node.startswith("metric:")]
    can = {node.split(":")[1] for node in metrics if compare.additive(node, NODES, EDGES)}
    assert can == {"a", "b", "net", "minus"}


CERTIFIED = {
    "m": {
        "names": ["m"],
        "definition": "What m counts.",
        "tables": ["s.t"],
        "dimensions": {"name"},
        "breakdowns": ["m__name"],
        "additive": True,
    },
    "rate": {
        "names": ["rate"],
        "definition": "",
        "tables": ["s.t"],
        "dimensions": set(),
        "breakdowns": [],
        "additive": False,
    },
}


class Session:
    def __init__(self, error=None):
        self.ask, self.error = platform(), error

    async def call_tool(self, name, arguments, read_timeout_seconds):
        if arguments.get("limit") == 1:  # the first or last day of the data
            day = FIRST if arguments["order_by"] == ["metric_time__day"] else LAST
            return copilot._result({"rows": [[str(day), 1]]})
        if self.error:
            return copilot._error("invalid_query", self.error)
        return copilot._result(await self.ask(arguments))


@pytest.fixture
def ask(monkeypatch):
    monkeypatch.setattr(copilot, "certified_metrics", lambda: CERTIFIED)

    def ask(session=None, ran=None, **arguments):
        there = SimpleNamespace(
            stale_after={}, check_results=None, daily_rows=(), counting_changes=()
        )
        result = asyncio.run(
            copilot.compare_periods(session or Session(), {"metric": "m"} | arguments, there, ran)
        )
        payload = json.loads(result.content[0].text)
        assert result.is_error == ("error" in payload)
        return payload.get("error") or payload

    return ask


PERIOD = {"start": str(AFTER[0]), "end": str(AFTER[1])}


def test_a_comparison_has_all_that_goes_with_a_certified_number(ask):
    ran = []
    result = ask(ran=ran, **PERIOD)
    assert result["source"] == {"certified": True, "metrics": ["m"], "tables": ["s.t"]}
    assert result["definitions"] == {"m": "What m counts."}
    assert result["data_up_to"] == {"s.t": str(LAST)}
    assert result["warnings"] == []
    # Without an earlier period: as many days, just before.
    assert result["periods"]["before"] == {"start": str(BEFORE[0]), "end": str(BEFORE[1])}
    assert ran == ["S", "S"] and len(result["queries"]) == 2


@pytest.mark.parametrize(
    ("earlier", "codes"),
    [
        (("2026-11-01", "2026-11-29"), ["periods_differ"]),
        (("2026-10-01", "2026-10-14"), ["starts_before_data", "nothing_found", "periods_differ"]),
    ],
)
def test_a_comparison_warns_about_its_periods(ask, earlier, codes):
    result = ask(before_start=earlier[0], before_end=earlier[1], **PERIOD)
    assert [warning["code"] for warning in result["warnings"]] == codes


def test_a_comparison_says_when_little_is_known_of_the_usual(ask):
    result = ask(start="2026-11-16", end="2026-11-22")
    assert [w["code"] for w in result["warnings"]] == ["few_usual_weeks"]
    assert "2 weeks instead of 4" in result["warnings"][0]["message"]


@pytest.mark.parametrize(
    ("arguments", "code"),
    [
        ({"metric": "rate"} | PERIOD, "not_additive"),
        ({"metric": "mrr"} | PERIOD, "unknown_metric"),
        ({"metric": None} | PERIOD, "invalid_query"),
        ({}, "invalid_query"),
        ({"start": "2026-12-01", "end": "last week"}, "invalid_query"),
        ({"start": "2026-12-02", "end": "2026-12-01"}, "invalid_query"),
        ({"before_start": "2026-11-01"} | PERIOD, "invalid_query"),
        ({"before_start": "2026-11-20", "before_end": PERIOD["start"]} | PERIOD, "invalid_query"),
        ({"start": "0001-01-01", "end": "0001-01-02"}, "invalid_query"),
    ],
)
def test_a_comparison_that_makes_no_sense_is_refused(ask, arguments, code):
    assert ask(**arguments)["code"] == code


def test_an_error_of_the_platform_is_passed_on(ask):
    assert ask(Session("no such filter"), **PERIOD)["message"] == "no such filter"


USUAL = "2026-11-02"  # the first of the usual weeks


@pytest.mark.parametrize("bad", [[BEFORE[0]], [AFTER[0]], [USUAL], [BEFORE[0], AFTER[0]]], ids=str)
def test_a_comparison_is_held_back_when_a_check_failed_for_any_of_its_days(ask, monkeypatch, bad):
    def failed(_platform, _tables, arguments):
        start = arguments["start"]
        wrong = start in map(str, bad)
        return ({"s.t": {f"check of {start}": BEFORE}} if wrong else {}), []

    monkeypatch.setattr(copilot, "_verdicts", failed)
    error = ask(**PERIOD)
    assert error["code"] == copilot.verdicts.FAILED
    assert all(f"check of {day}" in error["message"] for day in bad)


def test_a_check_that_failed_in_two_periods_is_named_with_all_its_days(ask, monkeypatch):
    def failed(_platform, _tables, query):
        return {"s.t": {"adds_up": (D(query["start"]), D(query["end"]))}}, []

    monkeypatch.setattr(copilot, "_verdicts", failed)
    assert f"adds_up (from {USUAL} until {AFTER[1]})" in ask(**PERIOD)["message"]


def test_a_day_is_compared_without_what_is_usual_in_a_week(ask, monkeypatch):
    read = []
    monkeypatch.setattr(
        copilot, "_verdicts", lambda _p, _t, query: (read.append(query), ({}, []))[1]
    )
    assert ask(start="2026-12-01", end="2026-12-01")["warnings"] == []
    assert [query["start"] for query in read] == ["2026-11-30", "2026-12-01"]


def test_only_days_the_data_covers_make_periods_equal(ask):
    result = ask(
        start="2026-12-30", end="2027-01-12", before_start="2026-11-01", before_end="2026-11-14"
    )
    [warning] = [w for w in result["warnings"] if w["code"] == "periods_differ"]
    assert "14 days of the earlier period and 2 of the later" in warning["message"]


def test_a_week_that_is_not_over_is_no_full_week(ask, monkeypatch):
    class Today(dt.date):
        @classmethod
        def today(cls):
            return cls(2026, 12, 13)  # the last day of PERIOD

    monkeypatch.setattr(copilot.dt, "date", Today)
    assert len(ask(**PERIOD)["weeks_after"]) == 1


def test_a_comparison_that_takes_too_long_says_so(ask, monkeypatch):
    class Slow(Session):
        async def call_tool(self, name, arguments, read_timeout_seconds):
            await asyncio.sleep(0 if arguments.get("limit") else 5)
            return await super().call_tool(name, arguments, read_timeout_seconds)

    monkeypatch.setattr(copilot, "CALL_SECONDS", 0.2)
    assert ask(Slow(), **PERIOD)["code"] == copilot.UNAVAILABLE
