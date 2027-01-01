"""Which chart a result gets (ADR-0045), with hand-written rows."""

import pytest
from web import view
from web.charts import charts, only_redraws, pies, wanted


def made(columns, *rows, **more):
    return charts({"title": "", "columns": columns, "rows": list(rows)}, view._words, **more)


def test_months_give_a_line_in_order_of_time():
    [chart] = made(["metric_time__month", "net_revenue"], ["2026-11-01", 122.5], ["2026-10-01", 9])
    assert chart == {
        "kind": "lines",
        "title": "net revenue by month",
        "labels": ["Oct 2026", "Nov 2026"],
        "ticks": ["Oct 2026", "Nov 2026"],
        "series": [{"name": "net revenue", "values": [9, 122.5]}],
        "low": 0,
        "high": 122.5,
    }


@pytest.mark.parametrize("column", ["event_date", "metric_time__day", "day"])
def test_missing_days_are_a_gap_and_not_a_zero(column):
    days = [["2026-10-12", 789], ["2026-10-16", 871], ["2026-10-17", 927]]
    [chart] = made([column, "n"], *days)
    assert chart["series"][0]["values"] == [789, None, None, None, 871, 927]
    assert (chart["labels"][1], chart["ticks"][1]) == ("13 Oct 2026", "13 Oct")


def test_a_missing_value_is_a_gap_too():
    [chart] = made(["day", "n"], ["2026-10-12", 1], ["2026-10-13", None], ["2026-10-14", 3])
    assert chart["series"][0]["values"] == [1, None, 3]


@pytest.mark.parametrize(
    ("column", "dates", "labels"),
    [
        ("date_trunc('month', event_time)", ["2026-11-01", "2026-12-01"], ["Nov 2026", "Dec 2026"]),
        ("week", ["2026-12-28", "2027-01-11"], ["28 Dec", "4 Jan", "11 Jan"]),
        ("week_start", ["2026-12-07", "2026-12-14"], ["7 Dec", "14 Dec"]),
        ("month", ["2026-11", "2027-01"], ["Nov 2026", "Dec 2026", "Jan 2027"]),
        ("started", ["2026-11-01 00:00:00", "2026-11-02T00:00:00"], ["1 Nov", "2 Nov"]),
        ("metric_time__quarter", ["2026-07-01", "2026-10-01"], ["Q3 2026", "Q4 2026"]),
        ("metric_time__year", ["2025-01-01", "2026-01-01"], ["2025", "2026"]),
        ("metric_time__day", ["2026-10-12", "2026-10-14"], ["12 Oct", "13 Oct", "14 Oct"]),
    ],
)
def test_the_points_follow_what_a_date_stands_for(column, dates, labels):
    [chart] = made([column, "n"], *([date, 1] for date in dates))
    assert chart["ticks"] == labels


def test_a_date_and_one_breakdown_give_a_line_for_each_part():
    rows = [["2026-10-01", "DE", 1], ["2026-10-01", None, 2], ["2026-11-01", "DE", 3]]
    [chart] = made(["metric_time__month", "revenue__country", "net_revenue"], *rows)
    assert chart["title"] == "net revenue by month and revenue country"
    assert chart["series"] == [
        {"name": "DE", "values": [1, 3]},
        {"name": "not known", "values": [2, None]},
    ]


def test_one_breakdown_gives_bars_with_the_biggest_first():
    [chart] = made(["region", "n"], ["EU", 5], ["US", 9], ["Asia", None], [None, -2])
    assert chart["kind"] == "bars"
    assert [(g["label"], g["values"]) for g in chart["groups"]] == [
        ("US", [9]),
        ("EU", [5]),
        ("not known", [-2]),
        ("Asia", [None]),
    ]
    assert (chart["low"], chart["high"]) == (-2, 9)


def test_an_id_beside_its_name_is_no_second_breakdown():
    columns = ["revenue__org_id", "revenue__org_name", "net_revenue"]
    [chart] = made(columns, ["o1", "Acme", 1], ["o2", "Bolt", 2])
    assert [group["label"] for group in chart["groups"]] == ["Bolt", "Acme"]
    assert made(columns, ["o1", "Acme", 1], ["o2", "Acme", 2]) == []  # two of that name
    days = [["2026-10-01", "o1", "Acme", 1], ["2026-10-02", "o2", "Acme", 2]]
    assert made(["day", "org_id", "org_name", "n"], *days) == []


def test_each_measure_gets_its_own_chart():
    found = made(["region", "clicks", "rate"], ["EU", 500, 0.9], ["US", 900, 0.1])
    assert [(chart["title"], chart["high"]) for chart in found] == [
        ("clicks by region", 900),
        ("rate by region", 0.9),
    ]
    assert [[g["label"] for g in chart["groups"]] for chart in found] == [["US", "EU"]] * 2


@pytest.mark.parametrize(
    ("columns", "rows"),
    [
        (["n"], [[5]]),
        (["region", "n"], [["EU", 5]]),
        (["region", "n"], []),
        (["region", "plan", "n"], [["EU", "a", 5], ["US", "a", 6]]),
        (
            ["day", "region", "plan", "n"],
            [["2026-10-01", "EU", "a", 5], ["2026-10-02", "EU", "a", 6]],
        ),
        (["region", "n"], [["EU", 5], ["EU", 6]]),
        (["region", "n"], [[f"r{i}", i] for i in range(21)]),
        (["day", "n"], [["2026-10-01", 1], ["2026-10-01", 2]]),
        (["event_date", "n"], [["2026-10-01", 1], ["2026-10-04", 2]]),  # every third day, or gaps?
        (["event_date", "n"], [["2026-11-02", 1], ["2026-11-09", 2]]),  # Mondays, or weeks?
        (["event_date", "n"], [["2026-10-01", 1], ["2026-11-01", 2]]),
        (["day", "n"], [["2026-10-01", 1], [None, 2]]),
        (["day", "part", "n"], [["2026-10-01", None, 1], ["2026-10-02", "not known", 2]]),
        (["region", "year"], [["EU", 2025], ["US", 2026]]),
        (["region", "yr"], [["EU", 2025], ["US", 2026]]),
        (["region", "date_part('month', day)", "n"], [["EU", 1, 5], ["US", 2, 6]]),
        (["experiment__variant", "experiment_conversion_rate"], [["a", 0.6], ["b", 0.7]]),
        (["region", "order_year", "n"], [["EU", 2025, 1], ["US", 2026, 2]]),
        (["week", "n"], [["2026-10-05", 1], ["2026-10-09", 2]]),
        (["day", "n"], [["1990-01-01", 1], ["2026-10-09", 2]]),
        (["region", "n"], [["EU", None], ["US", None]]),
        (["region", "plan"], [["EU", "a"], ["US", "b"]]),
        (["a", "b"], [[1, 2], [3, 4]]),
        (["region", "ok"], [["EU", True], ["US", False]]),
        (["region", *"abcde"], [["EU", 1, 2, 3, 4, 5], ["US", 1, 2, 3, 4, 5]]),
        (["region", "n", "n"], [["EU", 1, 2], ["US", 3, 4]]),
    ],
)
def test_anything_else_stays_a_table(columns, rows):
    assert made(columns, *rows) == []


def test_a_measure_can_have_a_period_in_its_name():
    assert len(made(["region", "eur_last_month"], ["EU", 5], ["US", 2000])) == 1


@pytest.mark.parametrize(
    ("given", "ranked"),
    [
        ({"order_by": ["-net_revenue"], "limit": 3}, "net_revenue"),
        ({"order_by": ["net_revenue", "region"], "limit": 3}, "net_revenue"),
        ({"order_by": ["region"], "limit": 3}, None),
        ({"order_by": ["-net_revenue"]}, None),
        ({"limit": 3}, None),
    ],
)
def test_only_an_order_by_the_metric_says_which_are_the_biggest(given, ranked):
    assert view._ranked({"metrics": ["net_revenue", "mrr"]} | given) == ranked


def test_amounts_by_currency_get_bars_only_from_a_metric():
    rows = [["EUR", 5], ["INR", 140]]
    assert made(["currency", "amount"], *rows, certified=False) == []
    assert len(made(["revenue__currency", "net_revenue"], *rows)) == 1


def test_an_ab_test_stays_a_table():
    versions = {"columns": ["variant", "visitors"], "rows": [["a", 5], ["b", 4]]}
    assert charts(versions | {"title": "Versions"}, view._words) == []


def test_a_comparison_shows_both_periods_beside_each_other():
    periods = ["2026-11-01 to 2026-11-07", "2026-11-08 to 2026-11-14", "change"]
    [total] = made(["metric", *periods], ["net revenue", 45, 43, -2])
    assert total["series"] == periods[:2]
    assert total["groups"] == [{"label": "net revenue", "values": [45, 43], "change": -2}]
    rows = [["country", "DE", 9, 5, -4], ["country", "US", 1, 3, 2], ["plan", "pro", 20, None, -20]]
    country, plan = made(["split by", "part", *periods], *rows)
    assert (country["title"], plan["title"]) == ("country", "plan")
    assert [group["label"] for group in country["groups"]] == ["DE", "US"]
    assert country["high"] == plan["high"] == 20  # one scale, so that they can be compared
    assert made(["split by", "part", *periods]) == []


def test_charts_come_with_the_answer_and_keep_its_label_and_warnings():
    table = {"title": "", "columns": ["region", "n"], "rows": [["EU", 5], ["US", 6]]}
    step = {"words": "w", "certified": False, "warnings": ["Days are missing."], "tables": [table]}
    answer = {"label": "uncertified", "steps": [{"words": "looks"}, step | {"notes": []}]}
    looked, drawn = view.with_charts(answer)["steps"]
    assert looked == {"words": "looks"}
    assert drawn["tables"][0]["charts"][0]["kind"] == "bars"
    assert (drawn["certified"], drawn["warnings"]) == (False, ["Days are missing."])
    assert "charts" not in table  # nothing of it is saved
    cut = step | {"notes": [view.MORE_ROWS]}
    days = {"title": "", "columns": ["day", "n"], "rows": [["2026-10-01", 5], ["2026-10-02", 6]]}
    ranked = cut | {"ranked": "n", "tables": [table, days]}
    found = view.with_charts({"steps": [cut, ranked]})["steps"]
    assert [[len(t["charts"]) for t in one["tables"]] for one in found] == [[0], [1, 0]]
    two = {"title": "", "columns": ["region", "n", "m"], "rows": [["EU", 5, 1], ["US", 6, 9]]}
    [step] = view.with_charts({"steps": [ranked | {"tables": [two]}]})["steps"]
    assert [chart["title"] for chart in step["tables"][0]["charts"]] == ["n by region"]
    assert view.with_charts({"type": "stopped"}) == {"type": "stopped"}


PARTS = {"a": 1, "b": 9, "c": 4, "d": 5, "e": 6, "f": 3}


def months(count, parts=PARTS):
    """The parts in each of the months. One of them falls to 2 in the last."""
    return [
        [f"2026-{9 + at:02}-01", part, 2 if part == "b" and at == count - 1 else value]
        for at in range(count)
        for part, value in parts.items()
    ]


def test_more_parts_than_lines_are_bars_for_a_few_months_the_highest_now_first():
    [chart] = made(["month", "country", "n"], *months(2))
    assert (chart["kind"], chart["series"]) == ("bars", ["Sep 2026", "Oct 2026"])
    assert [group["label"] for group in chart["groups"]] == ["e", "d", "c", "f", "b", "a"]
    assert chart["groups"][4]["values"] == [9, 2]
    [chart] = made(["month", "country", "n"], *months(1))
    assert (chart["title"], chart["series"]) == ("n by country, Sep 2026", ["Sep 2026"])
    [chart] = made(["month", "country", "n"], *months(2)[:-1])
    assert chart["groups"][-1] == {"label": "f", "values": [3, None]}  # no row, and no zero


def test_more_parts_than_lines_over_a_longer_time_are_the_highest_lines():
    [chart] = made(["month", "country", "n"], *months(4), adds=lambda _: True)
    assert chart["kind"] == "lines"
    assert [line["name"] for line in chart["series"]] == ["b", "e", "d", "c", "f"]
    assert chart["note"] == ("The 5 highest of 6, by their total here. The table has all of them.")
    # A rate has no total: one that is there for a single month isn't low.
    rows = [*months(4), ["2026-09-01", "g", 8]]
    [chart] = made(["month", "country", "rate"], *rows)
    assert chart["series"][0]["name"] == "g"
    assert "average" in chart["note"]


def test_bars_or_lines_are_taken_where_they_fit_when_asked_for():
    few = months(2, {"a": 1, "c": 4})
    assert made(["month", "country", "n"], *few)[0]["kind"] == "lines"
    assert made(["month", "country", "n"], *few, kind="bars")[0]["kind"] == "bars"
    assert made(["month", "country", "n"], *months(2), kind="lines")[0]["kind"] == "lines"
    [chart] = made(["month", "n"], ["2026-09-01", 5], ["2026-11-01", 6], kind="bars")
    assert chart["groups"] == [
        {"label": "Sep 2026", "values": [5]},
        {"label": "Nov 2026", "values": [6]},
    ]


def pie(columns, *rows, **given):
    table = {"title": "", "columns": columns, "rows": list(rows)}
    return pies(table, view._words, **{"certified": True, "adds": lambda _: True} | given)


def test_pies_have_the_biggest_parts_and_the_rest_together_for_each_month():
    parts = PARTS | {"g": 2, "h": 1, "i": 0.5}
    [chart], why = pie(["metric_time__month", "country", "net_revenue"], *months(2, parts))
    assert (chart["title"], why) == ("net revenue by country", "")
    assert chart["names"] == ["e", "b", "d", "c", "f", "g", "a", "Other (2)"]
    assert chart["note"] == "Other: h, i."
    assert chart["pies"] == [
        {"label": "Sep 2026", "values": [6, 9, 5, 4, 3, 2, 1, 1.5], "total": 31.5},
        {"label": "Oct 2026", "values": [6, 2, 5, 4, 3, 2, 1, 1.5], "total": 24.5},
    ]
    [chart], _ = pie(["country", "n"], [None, 1], ["b", 2])
    assert (chart["names"], chart["pies"][0]["label"]) == (["b", "not known"], "")


@pytest.mark.parametrize(
    ("columns", "rows", "given", "why"),
    [
        (["country", "n"], [["a", 5], ["b", -1]], {}, "below zero for b"),
        (
            ["country", "rate"],
            [["a", 0.5], ["b", 0.1]],
            {"adds": lambda _: False},
            "values of rate don't",
        ),
        (["country", "n"], [["a", 5], ["b", 1]], {"cut": True}, "more rows"),
        (["country", "n"], [["a", 5], ["b", None]], {}, "isn't known for every part"),
        (["country", "n"], [["a", 0], ["b", 0]], {}, "adds up to zero"),
        (["month", "country", "n"], months(4), {}, "this has 4. Ask for up to 3"),
        (["month", "n"], [["2026-09-01", 5], ["2026-10-01", 6]], {}, "for each part"),
        (["country", "plan", "n"], [["a", "x", 5], ["b", "x", 6]], {}, "for each part"),
        (["country", "n"], [["a", 5], ["a", 6]], {}, "for each part"),
        (["variant", "n"], [["a", 5], ["b", 6]], {}, "for each part"),
        (["n"], [[5]], {}, "for each part"),
    ],
)
def test_parts_that_make_no_whole_get_no_pie_and_a_reason(columns, rows, given, why):
    made, said = pie(columns, *rows, **given)
    assert made == [] and why in said


@pytest.mark.parametrize(
    ("question", "kind"),
    [
        ("Net revenue by country as a pie chart", "pies"),
        ("show that as pies", "pies"),
        ("Why wasn't this a pie chart?", "pies"),
        ("a bar chart instead of a pie", "bars"),
        ("not a pie, as bars please", "bars"),
        ("don't use bars, use lines", "lines"),
        ("No pie chart please", None),
        ("I don't want a pie", None),
        ("Don't show that as a pie", None),
        ("Why don't you show a pie?", "pies"),
        ("I don't want bars but a pie", "pies"),
        ("Turn the bar chart into a pie chart", "pies"),
        ("Switch the pie to a bar chart", "bars"),
        ("What was net revenue in November?", None),
        ("How many customers barely use it?", None),
        ("Revenue of the pier product line", None),
    ],
)
def test_the_question_says_which_chart_is_wanted(question, kind):
    assert wanted(question) == kind


@pytest.mark.parametrize(
    ("question", "only"),
    [
        ("show that as a pie", True),
        ("Why wasnt this a pie chart?", True),
        ("Can you draw a graphical pie?", True),
        ("Can you make it a bar chart instead?", True),
        ("Turn the bar chart into a pie chart", True),
        ("one pie per month please", False),  # it may need months that aren't there
        ("a pie for each month", False),
        ("the same for another month as a pie", False),
        ("Don't show that as a pie", False),
        ("a pie and bars", False),
        ("Turn the pie into a table", False),
        ("Is that all in the pie?", False),
        ("I didn't want a pie", False),
        ("show November as a pie", False),
        ("clicks as a pie", False),
        ("no pie", False),
        ("show that", False),
    ],
)
def test_only_another_chart_is_told_from_a_question(question, only):
    assert only_redraws(question) is only


@pytest.mark.parametrize(
    ("sql", "adds"),
    [
        ("SELECT type, count(*) AS n FROM t GROUP BY 1", True),
        ('SELECT sum(amount) AS "n", type FROM t GROUP BY 2', True),
        ("SELECT type, count(DISTINCT org) AS n FROM t GROUP BY 1", False),
        ("SELECT type, avg(amount) AS n FROM t GROUP BY 1", False),
        ("SELECT type, sum(a) / count(*) AS n FROM t GROUP BY 1", False),
        ("SELECT type, count(*) AS n FROM t GROUP BY 1 HAVING count(*) > 5", False),
        ("SELECT type, count(*) AS n FROM t GROUP BY ROLLUP (type)", False),
        ("SELECT type, count(*) AS n FROM t GROUP BY 1 OFFSET 2", False),
        ("SELECT type, count(*) AS n FROM t GROUP BY 1 FETCH FIRST 2 ROWS ONLY", False),
        ("WITH x AS (SELECT count(*) AS n FROM t) SELECT type, n FROM x", False),
        ("", False),
    ],
)
def test_a_column_of_sql_adds_up_only_if_it_plainly_is_a_sum_or_count(sql, adds):
    assert view._sums(sql, "n") is adds


def test_a_step_without_the_chart_asked_for_says_why_and_keeps_its_usual_one():
    table = {"title": "", "columns": ["region", "rate"], "rows": [["EU", 5], ["US", 6]]}
    step = {"words": "w", "certified": True, "warnings": [], "notes": [], "tables": [table]}
    for additive, kind, notes in ((["rate"], "pies", 0), ([], "pies", 1), ([], "lines", 1)):
        [found] = view.with_charts({"steps": [step]}, additive, kind)["steps"]
        assert found["tables"][0]["charts"][0]["kind"] == ("bars" if notes else "pies")
        assert len(found["notes"]) == notes
    assert step["notes"] == []


def test_a_measure_without_a_pie_keeps_its_usual_chart_and_a_filter_is_said():
    table = {"title": "", "columns": ["region", "n", "rate"], "rows": [["EU", 5, 1], ["US", 6, 2]]}
    step = {"words": "w", "certified": True, "warnings": [], "notes": [], "tables": [table]}
    [found] = view.with_charts({"steps": [step]}, ["n"], "pies")["steps"]
    drawn = found["tables"][0]["charts"]
    assert [(c["kind"], c["title"]) for c in drawn] == [
        ("pies", "n by region"),
        ("bars", "rate by region"),
    ]
    sql = "SELECT region, count(*) AS n FROM t WHERE day > '2026-10-01' GROUP BY 1"
    [found] = view.with_charts({"steps": [step | {"certified": False, "sql": sql}]}, (), "pies")[
        "steps"
    ]
    assert "WHERE leaves rows out" in found["notes"][0]


def test_a_part_without_a_row_is_not_a_zero_in_a_pie():
    [chart], _ = pie(["month", "country", "n"], *months(2)[:-1])
    assert chart["pies"][1]["values"][chart["names"].index("f")] is None
