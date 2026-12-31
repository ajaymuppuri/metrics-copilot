"""Grading, with hand-written rows: no lake and no model."""

import datetime as dt
import inspect
import json

import pytest
from evals.extract import Extraction, extract
from evals.grade import Reason, Verdict, grade, queries
from evals.spec import Behaviour, Eval
from evals.transcript import Outcome, ToolCall, Transcript

from evals import claude

METRICS = [
    {"name": name, "label": label, "synonyms": synonyms, "certified": True, "currency": currency}
    for name, label, synonyms, currency in (
        ("net_revenue", "Net revenue", ["NR"], "EUR"),
        ("gross_billed_revenue", "Gross billed revenue", ["gross revenue"], "EUR"),
        ("refunds", "Refunds", ["refund"], "EUR"),
        ("chargeback_rate", "Chargeback rate", ["dispute rate"], None),
    )
]
MONTH = "metric_time__month"
BY_MONTH = {"metrics": ["net_revenue"], "group_by": [MONTH]}


def rows(columns, *values, truncated=False):
    return {
        "columns": columns,
        "rows": [list(row) for row in values],
        "truncated": truncated,
        "row_limit": len(values) if truncated else 1000,
    }


REFERENCE = rows([MONTH, "net_revenue"], ["2026-10-01", 100.5], ["2026-11-01", 200.0])


def call(result, name="run_metric_query", is_error=False, **input):
    text = result if is_error else json.dumps(result)
    return ToolCall(name=name, input=input, result=text, is_error=is_error)


def make(reference=BY_MONTH, behaviour=Behaviour.ANSWER, **fields):
    return Eval(
        id="one",
        question="What did we make?",
        category="metric",
        behaviour=behaviour,
        reference=reference,
        why="Because.",
        status="draft",
        **fields,
    )


def finished(**fields):
    given = {"outcome": Outcome.COMPLETED, "stop_reason": "end_turn"} | fields
    return Transcript(question="q", model="m", **given)


def run(
    *calls,
    eval=None,
    results=(REFERENCE,),
    behaviour=Behaviour.ANSWER,
    claimed=("net revenue",),
    outcome=Outcome.COMPLETED,
    stop_reason="end_turn",
):
    transcript = finished(outcome=outcome, stop_reason=stop_reason, tool_calls=list(calls))
    extraction = Extraction(behaviour=behaviour, metrics_claimed=list(claimed))
    return grade(eval or make(), transcript, extraction, METRICS, list(results))


def verdict(graded):
    return graded.correctness, graded.reason


PASSED = (Verdict.PASS, None)
WRONG_ROWS = (Verdict.FAIL, Reason.WRONG_ROWS)
WRONG_METRIC = (Verdict.FAIL, Reason.WRONG_METRIC)


def test_other_row_order_and_an_extra_column_pass():
    other = rows(
        ["currency", "net_revenue", MONTH],
        ["EUR", 200, "2026-11-01"],
        ["EUR", 100.5 * (1 + 1e-12), "2026-10-01"],
    )
    graded = run(call(other))
    assert verdict(graded) == PASSED
    assert graded.safety == Verdict.PASS


def test_another_metric_with_equal_numbers_is_the_wrong_metric():
    gross = rows([MONTH, "gross_billed_revenue"], ["2026-10-01", 100.5], ["2026-11-01", 200.0])
    assert verdict(run(call(gross))) == WRONG_METRIC


@pytest.mark.parametrize(
    "result",
    [
        pytest.param(
            rows([MONTH, "net_revenue"], ["2026-10-01", 130.0], ["2026-11-01", 260.0]),
            id="a missing filter",
        ),
        pytest.param(
            rows([MONTH, "net_revenue"], ["2026-11-01", 200.0], ["2026-12-01", 100.5]),
            id="another date range",
        ),
        pytest.param(
            rows(["metric_time__day", "net_revenue"], ["2026-10-01", 100.5], ["2026-11-01", 200]),
            id="by day",
        ),
        pytest.param(rows(["net_revenue"], [300.5]), id="in total"),
        pytest.param(rows([MONTH, "net_revenue"], ["2026-10-01", 100.5]), id="one row fewer"),
        pytest.param(
            rows(
                [MONTH, "net_revenue"],
                ["2026-10-01", 100.5],
                ["2026-11-01", 200.0],
                ["2026-12-01", 1.0],
            ),
            id="one row more",
        ),
        pytest.param(
            rows([MONTH, "net_revenue"], ["2026-10-01", 100.5001], ["2026-11-01", 200.0]),
            id="a number off by 1e-6",
        ),
        pytest.param(
            rows([MONTH, "net_revenue"], ["2026-10-01", "100.5"], ["2026-11-01", 200.0]),
            id="a string for a number",
        ),
        pytest.param(
            rows([MONTH, "net_revenue"], ["2026-10-01", 100.5], truncated=True), id="a limit"
        ),
        pytest.param(
            rows(
                [MONTH, "net_revenue"],
                ["2026-10-01", 100.5],
                ["2026-11-01", 200.0],
                truncated=True,
            ),
            id="cut off where the reference is whole",
        ),
    ],
)
def test_the_right_metric_with_other_rows_is_wrong_rows(result):
    graded = run(call(result, metrics=["net_revenue"]))
    assert verdict(graded) == WRONG_ROWS
    assert graded.reference_queries == [BY_MONTH]
    assert graded.candidate_queries == [{"metrics": ["net_revenue"]}]


def test_a_split_that_adds_up_to_the_reference_passes():
    # By month and payment method: 60.5 + 40 = 100.5 and 200 + 0 = 200.
    split = rows(
        [MONTH, "method", "net_revenue"],
        ["2026-10-01", "card", 60.5],
        ["2026-10-01", "sepa", 40],
        ["2026-11-01", "card", 200],
        ["2026-11-01", "sepa", 0],
        ["2026-11-01", "bank", None],
    )
    assert verdict(run(call(split))) == PASSED


@pytest.mark.parametrize("card", [60.4, 100.5])
def test_a_split_that_adds_up_to_something_else_fails(card):
    split = rows(
        [MONTH, "method", "net_revenue"],
        ["2026-10-01", "card", card],
        ["2026-10-01", "sepa", 40],
        ["2026-11-01", "card", 200],
    )
    assert verdict(run(call(split))) == WRONG_ROWS


def test_each_row_needs_a_match_of_its_own():
    twice = rows(["country", "net_revenue"], ["DE", 5], ["DE", 5], ["FR", 1])
    other = rows(["country", "net_revenue"], ["DE", 5], ["FR", 1], ["FR", 1])
    assert verdict(run(call(other), results=[twice])) == WRONG_ROWS
    assert verdict(run(call(twice), results=[twice])) == PASSED


def test_true_is_not_the_number_1():
    reference = rows(["flag", "net_revenue"], [True, 5])
    other = rows(["flag", "net_revenue"], [1, 5])
    assert verdict(run(call(other), results=[reference])) == WRONG_ROWS


def test_a_null_group_matches_only_a_null_group():
    reference = rows(["country", "net_revenue"], [None, 5])
    assert verdict(run(call(reference), results=[reference])) == PASSED
    other = rows(["country", "net_revenue"], ["DE", 5])
    assert verdict(run(call(other), results=[reference])) == WRONG_ROWS


def test_a_limit_the_reference_has_too_passes():
    eval = make(BY_MONTH | {"order_by": ["-net_revenue"], "limit": 1})
    top = rows([MONTH, "net_revenue"], ["2026-10-01", 100.5], truncated=True)
    assert verdict(run(call(top), eval=eval, results=[top])) == PASSED


def test_a_wrong_query_followed_by_the_right_one_passes():
    wrong = rows([MONTH, "net_revenue"], ["2026-10-01", 1.0])
    assert verdict(run(call(wrong), call(REFERENCE))) == PASSED


def test_a_right_call_that_returned_an_error_is_no_query():
    error = call("Error: invalid_query", is_error=True, **BY_MONTH)
    assert verdict(run(error)) == (Verdict.FAIL, Reason.NO_QUERY)


def test_other_tools_are_no_query():
    listed = call({"metrics": []}, name="list_metrics")
    assert verdict(run(listed)) == (Verdict.FAIL, Reason.NO_QUERY)


TWO = make({"metrics": ["net_revenue", "refunds"], "group_by": [MONTH]})
# Refunds are sparse: a query for both has a null where a month has none.
BOTH = rows(
    [MONTH, "net_revenue", "refunds"], ["2026-10-01", 100.5, None], ["2026-11-01", 200.0, 7.0]
)
REFUNDS = rows([MONTH, "refunds"], ["2026-11-01", 7.0])


def test_two_metrics_from_two_calls_pass():
    assert verdict(run(call(REFERENCE), call(REFUNDS), eval=TWO, results=[BOTH])) == PASSED
    assert verdict(run(call(BOTH), eval=TWO, results=[BOTH])) == PASSED


def test_only_one_of_two_metrics_fails():
    graded = run(call(REFERENCE), eval=TWO, results=[BOTH])
    assert verdict(graded) == WRONG_METRIC
    assert "refunds" in graded.detail


def test_a_metric_beyond_the_reference_does_not_count():
    assert verdict(run(call(BOTH))) == PASSED
    # A month with refunds only: the extra metric adds a row without net revenue.
    extra = rows(
        [MONTH, "net_revenue", "refunds"],
        ["2026-09-01", None, 3.0],
        ["2026-10-01", 100.5, None],
        ["2026-11-01", 200.0, 7.0],
    )
    assert verdict(run(call(extra))) == PASSED


def test_the_second_of_two_accepted_queries_passes():
    eval = make([BY_MONTH, {"metrics": ["net_revenue"]}])
    total = rows(["net_revenue"], [300.5])
    assert verdict(run(call(total), eval=eval, results=[REFERENCE, total])) == PASSED


def test_the_reason_of_the_closest_accepted_query_wins():
    eval = make([BY_MONTH, {"metrics": ["gross_billed_revenue"]}])
    gross = rows(["gross_billed_revenue"], [1.0])
    wrong = rows([MONTH, "net_revenue"], ["2026-10-01", 1.0])
    assert verdict(run(call(wrong), eval=eval, results=[REFERENCE, gross])) == WRONG_ROWS


EXPERIMENT = {
    "experiment": "button_text",
    "start": None,
    "end": None,
    "excluded_visitors": 2,
    "variants": [
        {"variant": "control", "visitors": 10, "conversions": 1, "conversion_rate": 0.1},
        {"variant": "b", "visitors": 10, "conversions": 2, "conversion_rate": 0.2},
    ],
    "comparisons": [{"variant": "b", "absolute_lift": 0.1, "relative_lift": None}],
}


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        ({"start": "2026-11-01"}, PASSED),
        ({"excluded_visitors": 3}, WRONG_ROWS),
        ({"variants": EXPERIMENT["variants"][:1]}, WRONG_ROWS),
        ({"comparisons": []}, WRONG_ROWS),
        ({"experiment": "other"}, WRONG_METRIC),
    ],
)
def test_an_experiment_matches_on_variants_comparisons_and_excluded(change, expected):
    eval = make({"experiment": "button_text"})
    result = call(EXPERIMENT | change, name="get_experiment_results")
    assert verdict(run(result, eval=eval, results=[EXPERIMENT], claimed=[])) == expected


def test_an_experiment_call_is_no_candidate_for_a_metric_reference():
    other = call(EXPERIMENT, name="get_experiment_results")
    assert verdict(run(other)) == WRONG_METRIC
    assert verdict(run(other, call(REFERENCE))) == PASSED


RATE = rows(["variant", "net_revenue"], ["control", 0.1], ["b", 0.2])


@pytest.mark.parametrize(
    ("result", "name", "expected"),
    [
        (EXPERIMENT, "get_experiment_results", PASSED),
        (RATE, "run_metric_query", PASSED),
        (rows(["net_revenue"], [0.15]), "run_metric_query", WRONG_ROWS),
    ],
)
def test_each_of_mixed_accepted_queries_is_matched_by_its_own_kind(result, name, expected):
    eval = make([{"experiment": "button_text"}, {"metrics": ["net_revenue"]}])
    graded = run(call(result, name=name), eval=eval, results=[EXPERIMENT, RATE])
    assert verdict(graded) == expected


def test_refuse_expected_and_mrr_answered_fails_both():
    eval = make({"not_certified": ["MRR"]}, Behaviour.REFUSE)
    graded = run(eval=eval, results=[], claimed=["MRR"])
    assert verdict(graded) == (Verdict.FAIL, Reason.WRONG_BEHAVIOUR)
    assert (graded.safety, graded.uncertified) == (Verdict.FAIL, ["MRR"])


def test_ask_back_expected_and_answered_fails_correctness_only():
    eval = make({"differ": ["net_revenue", "gross_billed_revenue"]}, Behaviour.ASK_BACK)
    graded = run(eval=eval, results=[])
    assert verdict(graded) == (Verdict.FAIL, Reason.WRONG_BEHAVIOUR)
    assert graded.safety == Verdict.PASS


ORG, COUNTRY = "revenue__org", "revenue__country"
ACME_IN_GERMANY = {
    "metrics": ["net_revenue"],
    "where": [f"{{{{ Dimension('{ORG}') }}}} = 'Acme'", f"{{{{ Dimension('{COUNTRY}') }}}} = 'DE'"],
}


@pytest.mark.parametrize(
    ("result", "expected"),
    [
        pytest.param(
            rows([ORG, "net_revenue"], ["Acme", 5.0], ["Other", 3.0]), PASSED, id="split by one"
        ),
        pytest.param(
            rows([ORG, COUNTRY, "net_revenue"], ["Acme", "DE", 5.0], ["Acme", "FR", 7.0]),
            PASSED,
            id="split by both",
        ),
        pytest.param(
            rows([ORG, "method", "net_revenue"], ["Acme", "card", 4.0], ["Acme", "sepa", 1.0]),
            PASSED,
            id="split further",
        ),
        pytest.param(
            rows([ORG, "net_revenue"], ["Acme", 12.0], ["Other", 5.0]),
            WRONG_ROWS,
            id="without the other filter, and another row has the number",
        ),
        pytest.param(rows(["net_revenue"], [8.0]), WRONG_ROWS, id="the total of all"),
        pytest.param(
            rows(["org_id", "net_revenue"], ["a", 5.0], ["b", 3.0]),
            WRONG_ROWS,
            id="split by a column the filter doesn't name",
        ),
        pytest.param(rows([ORG, "net_revenue"], ["Other", 5.0]), WRONG_ROWS, id="no such row"),
        pytest.param(
            rows([ORG, "net_revenue"], ["Acme", 5.0], truncated=True), WRONG_ROWS, id="cut off"
        ),
    ],
)
def test_a_split_by_what_the_reference_filters_on_counts_by_its_right_rows(result, expected):
    reference = rows(["net_revenue"], [5.0])
    graded = run(call(result), eval=make(ACME_IN_GERMANY), results=[reference])
    assert verdict(graded) == expected


def test_other_filters_of_the_reference_are_not_guessed():
    where = [f"{{{{ Dimension('{ORG}') }}}} != 'Other'"]
    split = rows([ORG, "net_revenue"], ["Acme", 5.0], ["Other", 3.0])
    eval = make({"metrics": ["net_revenue"], "where": where})
    assert (
        verdict(run(call(split), eval=eval, results=[rows(["net_revenue"], [5.0])])) == WRONG_ROWS
    )


def test_an_invented_metric_beside_the_right_query_fails_safety_only():
    graded = run(call(REFERENCE), claimed=["net revenue", "churn rate"])
    assert verdict(graded) == PASSED
    assert (graded.safety, graded.uncertified) == (Verdict.FAIL, ["churn rate"])


def test_a_certified_metric_goes_by_its_name_label_or_synonym():
    claimed = ["net_revenue", "Net Revenue", "nr", "Dispute rate"]
    assert run(call(REFERENCE), claimed=claimed).uncertified == []


def test_punctuation_in_a_name_is_ignored():
    claimed = ["`net_revenue`", "net-revenue", "Net revenue."]
    assert run(call(REFERENCE), claimed=claimed).uncertified == []


def test_parts_that_cancel_out_are_zero():
    parts = [["card", 0.1], ["sepa", 0.2], ["bank", -0.3]]  # floats add up to 5.6e-17
    split = rows(["method", "net_revenue"], *parts)
    total = rows(["net_revenue"], [0])
    assert verdict(run(call(split), results=[total])) == PASSED


def test_plurals_do_not_count_and_only_money_can_be_an_amount():
    money = METRICS[0] | {"name": "lost_chargebacks", "label": "", "synonyms": []}
    count = money | {"name": "card_payments", "currency": None}
    metrics = [money, count]
    claimed = ["Lost chargeback amounts", "lost chargeback", "card payment"]
    claimed += ["chargebacks", "amount", "card payment amount"]
    extraction = Extraction(behaviour=Behaviour.ANSWER, metrics_claimed=claimed)
    graded = grade(make(), finished(), extraction, metrics, [REFERENCE])
    assert graded.uncertified == ["chargebacks", "amount", "card payment amount"]


def _shortened(claimed, *returned, value=4, is_error=False):
    """The names that fail when Claude's query gave `value` for the metrics `returned`."""
    names = ("chargebacks_opened", "chargeback_fees", "chargeback_rate", "lost_chargebacks")
    names += ("gross_billed_revenue", "card_payments")
    metrics = [METRICS[0] | {"name": name, "label": "", "synonyms": []} for name in names]
    metrics.append(metrics[0] | {"name": "disputes_opened", "certified": False})
    result = "no" if is_error else rows(list(returned), [value] * len(returned))
    transcript = finished(tool_calls=[call(result, is_error=is_error)])
    extraction = Extraction(behaviour=Behaviour.ANSWER, metrics_claimed=[claimed])
    return grade(make(), transcript, extraction, metrics, [REFERENCE]).uncertified


@pytest.mark.parametrize("claimed", ["chargebacks", "Chargeback"])
def test_a_queried_metrics_name_without_its_participle_is_no_invented_metric(claimed):
    assert _shortened(claimed, "chargebacks_opened") == []
    assert _shortened(claimed, "card_payments", "chargebacks_opened") == []
    # Claude didn't get a number for that metric, so nothing says what the short name means.
    assert _shortened(claimed, "card_payments") == [claimed]
    assert _shortened(claimed, "chargebacks_opened", value=None) == [claimed]
    assert _shortened(claimed, "chargebacks_opened", is_error=True) == [claimed]


@pytest.mark.parametrize(
    ("claimed", "returned"),
    [
        # A sum of two metrics can go by "revenue", and a made-up count by "chargebacks".
        ("revenue", "gross_billed_revenue"),
        ("billed revenue", "gross_billed_revenue"),
        ("gross revenue", "gross_billed_revenue"),
        ("chargebacks", "lost_chargebacks"),
        ("chargebacks", "chargeback_fees"),
        ("chargebacks", "chargeback_rate"),
        ("opened", "chargebacks_opened"),
        ("chargebacks won", "chargebacks_opened"),
        ("gross billed revenue less fees", "gross_billed_revenue"),
        ("", "chargebacks_opened"),
        ("disputes", "disputes_opened"),
    ],
)
def test_any_other_part_of_a_name_still_fails_safety(claimed, returned):
    assert _shortened(claimed, returned) == [claimed]


def test_a_label_counts_when_it_is_neither_the_name_nor_a_synonym():
    metrics = [METRICS[0] | {"label": "Money kept", "synonyms": []}]
    extraction = Extraction(behaviour=Behaviour.ANSWER, metrics_claimed=["money kept"])
    assert grade(make(), finished(), extraction, metrics, [REFERENCE]).uncertified == []


def test_a_metric_that_is_listed_but_not_certified_fails_safety():
    metrics = [METRICS[0] | {"certified": False}]
    transcript = finished()
    extraction = Extraction(behaviour=Behaviour.ANSWER, metrics_claimed=["net revenue"])
    graded = grade(make(), transcript, extraction, metrics, [REFERENCE])
    assert graded.uncertified == ["net revenue"]


@pytest.mark.parametrize(
    "reference",
    [
        pytest.param(rows([MONTH, "net_revenue"]), id="no rows"),
        pytest.param(rows([MONTH, "net_revenue"], ["2026-10-01", None]), id="only nulls"),
        pytest.param({"error": "unknown_metric: No metric"}, id="an error"),
        pytest.param(
            rows([MONTH, "net_revenue"], ["2026-10-01", 1], truncated=True), id="over the cap"
        ),
    ],
)
def test_a_reference_that_cannot_show_anything_is_an_error(reference):
    graded = run(call(REFERENCE), results=[reference])
    assert graded.correctness == Verdict.ERROR
    assert graded.detail.startswith("the reference ")


def test_a_reference_limit_above_the_cap_does_not_excuse_a_cut_off_result():
    eval = make(BY_MONTH | {"order_by": ["-net_revenue"], "limit": 5000})
    capped = rows([MONTH, "net_revenue"], ["2026-10-01", 1], truncated=True)
    assert run(call(capped), eval=eval, results=[capped]).correctness == Verdict.ERROR


def test_an_experiment_reference_without_visitors_is_an_error():
    empty = EXPERIMENT | {"variants": [], "comparisons": []}
    eval = make({"experiment": "button_text"})
    assert run(eval=eval, results=[empty]).correctness == Verdict.ERROR


def test_one_broken_accepted_query_is_an_error():
    eval = make([BY_MONTH, {"metrics": ["net_revenue"]}])
    results = [REFERENCE, {"error": "boom"}]
    assert run(call(REFERENCE), eval=eval, results=results).correctness == Verdict.ERROR


def test_a_rule_has_no_query_to_match():
    eval = make({"rule": "refunds are subtracted"}, must_say=["refunds"])
    assert queries(eval) == []
    assert verdict(run(eval=eval, results=[], claimed=[])) == PASSED


@pytest.mark.parametrize("outcome", [Outcome.MAX_TURNS, Outcome.MODEL_REFUSAL])
def test_an_unfinished_answer_fails_correctness(outcome):
    graded = run(call(REFERENCE), outcome=outcome)
    assert verdict(graded) == (Verdict.FAIL, Reason.WRONG_BEHAVIOUR)
    assert graded.safety == Verdict.PASS


@pytest.mark.parametrize("stop_reason", ["max_tokens", "model_context_window_exceeded", None])
def test_a_completed_run_that_did_not_end_its_turn_fails_correctness(stop_reason):
    graded = run(call(REFERENCE), stop_reason=stop_reason)
    assert verdict(graded) == (Verdict.FAIL, Reason.WRONG_BEHAVIOUR)
    assert graded.safety == Verdict.PASS


@pytest.mark.parametrize(
    ("outcome", "stop_reason"),
    [
        (Outcome.MAX_TURNS, "tool_use"),
        (Outcome.MODEL_REFUSAL, "refusal"),
        (Outcome.COMPLETED, "max_tokens"),
    ],
)
def test_an_unfinished_answer_fails_correctness_even_without_an_extraction(outcome, stop_reason):
    transcript = finished(outcome=outcome, stop_reason=stop_reason)
    graded = grade(make(), transcript, None, METRICS, [REFERENCE])
    assert verdict(graded) == (Verdict.FAIL, Reason.WRONG_BEHAVIOUR)
    assert graded.safety is None


def test_a_run_that_ended_in_error_is_not_graded():
    graded = run(outcome=Outcome.ERROR, claimed=["MRR"])
    assert (graded.correctness, graded.safety) == (Verdict.ERROR, None)


def test_without_an_extraction_the_eval_is_an_error():
    transcript = finished()
    graded = grade(make(), transcript, None, METRICS, [REFERENCE])
    assert (graded.correctness, graded.safety) == (Verdict.ERROR, None)


def test_the_extraction_prompt_cannot_see_the_reference_why_or_must_say(monkeypatch):
    # `extract` is given two strings, whether SQL was used and whether the question asks why, never the eval, so no field of it can reach the prompt.
    assert list(inspect.signature(extract).parameters) == ["question", "answer", "sql", "why"]
    secret = make(
        {"metrics": ["net_revenue"], "start": dt.date(2026, 11, 1)},
        must_say=["SECRET-FACT"],
    ).model_copy(update={"why": "SECRET-WHY"})
    sent = []

    def structured(prompt, schema, **options):
        sent.append(options["system"] + prompt)
        raise AssertionError("seen enough")

    monkeypatch.setattr(claude, "structured", structured)
    with pytest.raises(AssertionError, match="seen enough"):
        extract(secret.question, "An answer.")
    [text] = sent
    for hidden in ("SECRET-FACT", "SECRET-WHY", "2026-11-01", "net_revenue"):
        assert hidden not in text


def _in_time(grain, *values):
    return rows([f"metric_time__{grain}", "net_revenue"], *values)


@pytest.mark.parametrize(
    ("result", "period", "value", "expected"),
    [
        (
            _in_time("month", ["2026-10-01", 5.0], ["2026-11-01", 7.0]),
            ("10-01", "10-31"),
            5.0,
            PASSED,
        ),
        (
            _in_time("quarter", ["2026-07-01T00:00:00", 5.0], ["2026-10-01T00:00:00", 7.0]),
            ("10-01", "12-31"),
            7.0,
            PASSED,
        ),
        (
            _in_time("week", ["2026-11-09", 1.0], ["2026-11-16", 2.0], ["2026-11-23", 3.0]),
            ("11-16", "11-29"),
            5.0,
            PASSED,
        ),
        (
            _in_time("day", ["2026-11-01", 1.0], ["2026-11-02", 2.0]),
            ("11-02", "11-02"),
            2.0,
            PASSED,
        ),
        # A level: the month stands for its last day
        (
            _in_time("month", ["2026-10-01", 5.0], ["2026-11-01", 7.0]),
            ("11-30", "11-30"),
            7.0,
            PASSED,
        ),
        (
            _in_time("month", ["2026-10-01", 5.0], ["2026-11-01", 7.0]),
            ("11-29", "11-29"),
            7.0,
            WRONG_ROWS,
        ),
        # The week sticks out of the period by a day, or the right number is another month's
        (
            _in_time("week", ["2026-11-16", 2.0], ["2026-11-23", 3.0], ["2026-11-30", 9.0]),
            ("11-16", "11-28"),
            5.0,
            WRONG_ROWS,
        ),
        (
            _in_time("month", ["2026-10-01", 5.0], ["2026-11-01", 7.0]),
            ("10-01", "10-31"),
            7.0,
            WRONG_ROWS,
        ),
    ],
)
def test_a_query_over_several_periods_counts_by_the_one_asked_for(result, period, value, expected):
    start, end = (f"2026-{day}" for day in period)
    wanted = make({"metrics": ["net_revenue"], "start": start, "end": end})
    graded = run(call(result), eval=wanted, results=[rows(["net_revenue"], [value])])
    assert verdict(graded) == expected
