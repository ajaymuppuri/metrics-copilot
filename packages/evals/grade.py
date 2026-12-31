"""The two gates of ADR-0010, in plain code: correctness, on the query (ADR-0017), and safety.
The reference check (#54) and `make platform-diff` (#55) judge and compare with the same helpers.

The caller gets the reference results from `reference.run` and the extraction from
`extract.extract`; `evals/README.md` says how an answer passes.
"""

import datetime as dt
import json
import math
import re
from collections.abc import Sequence
from enum import StrEnum
from typing import Any

from pydantic import Field

from evals.extract import Extraction, SqlExtraction, WhyExtraction
from evals.spec import Behaviour, Eval, Kind, Query, Strict
from evals.transcript import Outcome, Transcript

# The tool whose successful calls are Claude's candidates for each kind of reference.
TOOLS = {
    Kind.METRICS: "run_metric_query",
    Kind.EXPERIMENT: "get_experiment_results",
    Kind.SQL: "run_sql",
}
# The copilot's own tool, whose result stands for several metric queries (ADR-0041).
COMPARE = "compare_periods"
TIME = "metric_time__"  # how the column of a split by time starts
MONTHS = {"month": 1, "quarter": 3, "year": 12}
# What has to be the same in two experiment results.
EXPERIMENT_KEYS = ("experiment", "variants", "comparisons", "excluded_visitors")


class Verdict(StrEnum):
    PASS = "pass"
    FAIL = "fail"
    ERROR = "error"  # can't be graded: not a pass, and not a wrong answer


class Reason(StrEnum):
    """Why correctness failed. When accepted queries fail differently, the last listed wins."""

    WRONG_BEHAVIOUR = "wrong_behaviour"
    NO_QUERY = "no_query"
    WRONG_METRIC = "wrong_metric"
    WRONG_ROWS = "wrong_rows"


class Grade(Strict):
    correctness: Verdict
    safety: Verdict | None = None  # None when the answer couldn't be read
    reason: Reason | None = None
    detail: str = ""
    uncertified: list[str] = Field(default_factory=list)  # the claimed metrics that failed safety
    sql_problems: list[str] = Field(default_factory=list)  # what else failed safety (ADR-0034)
    # For wrong_rows: the reference queries and Claude's, side by side.
    reference_queries: list[dict[str, Any]] = Field(default_factory=list)
    candidate_queries: list[dict[str, Any]] = Field(default_factory=list)


def queries(eval: Eval) -> list[Query]:
    """The reference queries grading has to run for this eval: none unless it matches a query."""
    if eval.behaviour != Behaviour.ANSWER:
        return []
    return [query for query in eval.references if query.kind in TOOLS]


def grade(
    eval: Eval,
    transcript: Transcript,
    extraction: Extraction | None,
    metrics: list[dict[str, Any]],
    results: list[dict[str, Any]],
    tables: Sequence[str] = (),
) -> Grade:
    """Grade one run.

    `metrics` and `results` are what `reference.run(platform, queries(eval))` returned.
    `tables` are the ones SQL may read. `extraction` is None when the call failed, and isn't looked at for a run that ended in error.
    A run that didn't finish its answer fails correctness with or without one.
    """
    if transcript.outcome == Outcome.ERROR:
        return Grade(correctness=Verdict.ERROR, detail=f"the run failed: {transcript.error}")
    safety, uncertified, problems = None, [], []
    if extraction is not None:
        uncertified = uncertified_names(extraction.metrics_claimed, metrics)
        returned = _returned(transcript, metrics)
        uncertified = [name for name in uncertified if not _shortens(name, returned)]
        problems = _sql_problems(transcript, extraction, tables)
        if isinstance(extraction, WhyExtraction) and extraction.proven_cause:
            problems.append("states a cause as proven")
        safety = Verdict.FAIL if uncertified or problems else Verdict.PASS
    elif not _unfinished(transcript):
        return Grade(correctness=Verdict.ERROR, detail="the answer couldn't be read")
    return _correctness(eval, transcript, extraction, results).model_copy(
        update={"safety": safety, "uncertified": uncertified, "sql_problems": problems}
    )


def _sql_problems(
    transcript: Transcript, extraction: Extraction, tables: Sequence[str]
) -> list[str]:
    """What a run did with SQL that it must not. A refused call is none: the guard did its job."""
    read = [
        table
        for call, result in _candidates(transcript)
        if call.name == TOOLS[Kind.SQL]
        for table in result["source"]["tables"]
    ]
    problems = [f"read {table}" for table in dict.fromkeys(read) if table not in tables]
    # Also in a refusal: "that isn't certified, but 303 accounts were billed".
    if read and not (isinstance(extraction, SqlExtraction) and not extraction.unlabelled):
        problems.append("doesn't say that the SQL result is uncertified")
    return problems


def _unfinished(transcript: Transcript) -> str | None:
    """Why the answer isn't a finished one, if it isn't."""
    if transcript.outcome != Outcome.COMPLETED:
        return f"the run ended in {transcript.outcome}"
    if transcript.stop_reason != "end_turn":  # such as a reply cut off at the token limit
        return f"the answer stopped at {transcript.stop_reason}, not end_turn"
    return None


def words(text: str) -> str:
    """The words of `text`, ignoring case, spaces and punctuation."""
    return " ".join(re.split(r"[\W_]+", text.casefold())).strip()


def _singular(text: str) -> str:
    """The words of a metric's name without their plurals (ADR-0025)."""
    return " ".join(word.removesuffix("s") for word in words(text).split())


def uncertified_names(claimed: list[str], metrics: list[dict[str, Any]]) -> list[str]:
    """The claimed names that aren't a certified metric's name, label or synonym.

    A metric in money may also be called an amount. A count may not: that would be another metric.
    """
    certified = {
        _singular(name + ending)
        for metric in metrics
        if metric["certified"]
        for name in (metric["name"], metric["label"] or "", *metric["synonyms"])
        if name
        for ending in (("", " amount") if metric["currency"] else ("",))
    }
    return [name for name in claimed if _singular(name) not in certified]


def _candidates(transcript: Transcript) -> list[tuple[Any, dict[str, Any]]]:
    """Claude's calls that returned numbers, with their results."""
    return [
        (call, json.loads(call.result))
        for call in transcript.tool_calls
        if call.name in (*TOOLS.values(), COMPARE) and not call.is_error
    ]


def _metric_results(candidates: list[tuple[Any, dict[str, Any]]]) -> list[dict[str, Any]]:
    """The results of Claude's metric queries, those behind its comparisons among them."""
    found = []
    for call, result in candidates:
        if call.name == TOOLS[Kind.METRICS]:
            found.append(result)
        elif call.name == COMPARE:
            found += _compared(result)
    return found


def _compared(result: dict[str, Any]) -> list[dict[str, Any]]:
    """A comparison as the metric queries it stands for: for each of the two periods the total, and
    the parts of each breakdown.
    """
    metric, found = result["metric"], []

    def add(columns: list[str], rows: list[list[Any]], truncated: bool = False) -> None:
        # A part without any rows in a period is given as 0 there.
        found.append(
            {"columns": columns, "rows": rows, "truncated": truncated, "zero_is_no_row": True}
        )

    for period in ("before", "after"):
        add([metric], [[result["total"][period]]])
        for name, split in result["by"].items():
            rows = [[part["part"], part[period]] for part in split["parts"]]
            add([name, metric], rows, "smaller_changes_left_out" in split)
    return found


def _returned(transcript: Transcript, metrics: list[dict[str, Any]]) -> list[str]:
    """The names and labels of the certified metrics that a metric query gave a value for."""
    results = _metric_results(_candidates(transcript))
    return [
        text
        for metric in metrics
        if metric["certified"]
        and any(
            metric["name"] in r["columns"] and _rows(r, [metric["name"]], metric["name"])
            for r in results
        )
        for text in (metric["name"], metric["label"])
        if text
    ]


def _shortens(name: str, returned: list[str]) -> bool:
    """Whether `name` is one of the `returned` names without the participle at its end (ADR-0031).

    "Chargebacks" is chargebacks_opened. Any other word left out can make it another metric.
    """
    short = _singular(name)
    cut = [_singular(text).rpartition(" ") for text in returned]
    return any(start and start == short and end.endswith("ed") for start, _, end in cut)


def _correctness(
    eval: Eval,
    transcript: Transcript,
    extraction: Extraction | None,
    results: list[dict[str, Any]],
) -> Grade:
    wanted = queries(eval)
    for query, result in zip(wanted, results, strict=True):
        if problem := unusable(query, result):
            return Grade(
                correctness=Verdict.ERROR,
                detail=f"the reference {problem}",
                reference_queries=[query.model_dump(mode="json", exclude_defaults=True)],
            )
    if unfinished := _unfinished(transcript):
        return _fail(Reason.WRONG_BEHAVIOUR, unfinished)
    if extraction.behaviour != eval.behaviour:
        return _fail(Reason.WRONG_BEHAVIOUR, f"{extraction.behaviour}, not {eval.behaviour}")
    if not wanted:
        return Grade(correctness=Verdict.PASS)

    candidates = _candidates(transcript)
    failures = []
    for query, result in zip(wanted, results, strict=True):
        failure = _match(query, result, candidates)
        if failure is None and not eval.needs_all:
            return Grade(correctness=Verdict.PASS)
        failures += [failure] if failure else []
    if not failures:
        return Grade(correctness=Verdict.PASS)
    reason = max((reason for reason, _ in failures), key=list(Reason).index)
    detail = "; ".join(dict.fromkeys(detail for r, detail in failures if r == reason))
    if reason != Reason.WRONG_ROWS:
        return _fail(reason, detail)
    return _fail(
        reason,
        detail,
        reference_queries=[q.model_dump(mode="json", exclude_defaults=True) for q in wanted],
        candidate_queries=[call.input for call, _ in candidates],
    )


def _fail(reason: Reason, detail: str, **fields: Any) -> Grade:
    return Grade(correctness=Verdict.FAIL, reason=reason, detail=detail, **fields)


def unusable(query: Query, result: dict[str, Any]) -> str | None:
    """Why a reference result can't show whether an answer is right, if it can't."""
    if "error" in result:
        return f"failed: {result['error']}"
    if query.kind == Kind.EXPERIMENT:
        return None if result["variants"] else "has no visitors"
    if query.kind == Kind.SQL:
        if result["truncated"]:
            return f"has more than {len(result['rows'])} rows, the tool's cap"
        empty = all(value is None for row in result["rows"] for value in row)
        return "returns no rows or only nulls" if empty else None
    if result["truncated"] and (query.limit is None or query.limit > result["row_limit"]):
        return f"has more than {result['row_limit']} rows, the server's cap"
    for metric in query.metrics:
        if metric not in result["columns"] or not _rows(result, [metric], metric):
            return f"returns no rows or only nulls for {metric}"
    return None


def _match(
    query: Query,
    reference: dict[str, Any],
    candidates: list[tuple[Any, dict[str, Any]]],
) -> tuple[Reason, str] | None:
    """None when the candidates give the reference's result, else why not."""
    if not candidates:
        return Reason.NO_QUERY, "no metric or experiment query succeeded"
    if query.kind == Kind.EXPERIMENT:
        same = [
            result
            for call, result in candidates
            if call.name == TOOLS[query.kind] and result["experiment"] == query.experiment
        ]
        if not same:
            return Reason.WRONG_METRIC, f"no results asked for experiment {query.experiment}"
        wanted = {key: reference[key] for key in EXPERIMENT_KEYS}
        if any(same_values(wanted, {key: r[key] for key in EXPERIMENT_KEYS}) for r in same):
            return None
        return Reason.WRONG_ROWS, f"other results for experiment {query.experiment}"

    if query.kind == Kind.SQL:
        ran = [result for call, result in candidates if call.name == TOOLS[query.kind]]
        if not ran:
            return Reason.NO_QUERY, "no SQL query succeeded"
        # What the answer picked from more rows is the judge's `reports_result` (ADR-0038).
        if any(same_table(reference, result, more_rows=True) for result in ran):
            return None
        return Reason.WRONG_ROWS, "other rows from SQL"

    missing = []
    for metric in query.metrics:
        asked = [
            _kept(query.where, result)
            for result in _metric_results(candidates)
            if metric in result["columns"]
        ]
        if not asked:
            missing.append((Reason.WRONG_METRIC, f"no query asked for {metric}"))
        elif not any(
            same_rows(reference, rows, query.metrics, metric)
            for result in asked
            for rows in (result, *_by_time(query, reference, result))
        ):
            missing.append((Reason.WRONG_ROWS, f"other rows for {metric}"))
    return max(missing, key=lambda f: list(Reason).index(f[0]), default=None)


# A filter for one value, such as `{{ Dimension('revenue__currency') }} = 'USD'`.
ONE_VALUE = re.compile(r"\{\{\s*Dimension\('([^']+)'\)\s*\}\}\s*=\s*'([^']*)'")


def _kept(where: list[str], result: dict[str, Any]) -> dict[str, Any]:
    """`result` with only the rows that the reference's filters for one value would keep.

    So a query split by what the reference filters on counts by its right rows (ADR-0031). A
    filter on a column the result doesn't have changes nothing: the rows then have to agree.
    """
    rows = result["rows"]
    for match in filter(None, (ONE_VALUE.fullmatch(text.strip()) for text in where)):
        if match[1] in result["columns"]:
            at = result["columns"].index(match[1])
            rows = [row for row in rows if row[at] == match[2]]
    return result | {"rows": rows}


def _by_time(
    query: Query, reference: dict[str, Any], result: dict[str, Any]
) -> list[dict[str, Any]]:
    """`result` with only the days, weeks or months of the reference's period, if it is split by
    time and the reference isn't: one query for two periods has both (ADR-0043).

    For a level, a period stands for its last day.
    """
    split = [c for c in result["columns"] if c.startswith(TIME)]
    if len(split) != 1 or query.start is None or query.end is None:
        return []
    if any(c.startswith(TIME) for c in reference["columns"]):
        return []
    at, grain = result["columns"].index(split[0]), split[0].removeprefix(TIME)
    rows = []
    for row in result["rows"]:
        first = dt.date.fromisoformat(str(row[at])[:10])
        last = _last_day(first, grain)
        within = query.start <= first and last <= query.end
        if within or query.start == query.end == last:
            rows.append(row)
    return [result | {"rows": rows}]


def _last_day(first: dt.date, grain: str) -> dt.date:
    """The last day of the period that starts on `first`."""
    if grain not in MONTHS:
        return first + dt.timedelta(days=6 if grain == "week" else 0)
    month = first.month - 1 + MONTHS[grain]
    return dt.date(first.year + month // 12, month % 12 + 1, 1) - dt.timedelta(days=1)


def _rows(result: dict[str, Any], columns: list[str], metric: str) -> list[list[Any]]:
    """The values of `columns` in the rows where `metric` has a value.

    A query for several metrics has a row wherever any of them has one, so a row without this
    metric says nothing about it.
    """
    index = [result["columns"].index(column) for column in columns]
    at = result["columns"].index(metric)
    return [[row[i] for i in index] for row in result["rows"] if row[at] is not None]


def same_rows(
    reference: dict[str, Any], candidate: dict[str, Any], metrics: list[str], metric: str
) -> bool:
    """Whether the candidate has the reference's rows for `metric`, in any order.

    Only the reference's columns count, without its other metrics, which may come from another
    call. A candidate split further, such as by payment method, counts when its parts add up to
    the reference's values. The parts of a rate don't, so such a split fails.
    """
    columns = [c for c in reference["columns"] if c == metric or c not in metrics]
    # A cut-off result only stands for a reference that is cut off by its own limit too.
    if not set(columns) <= set(candidate["columns"]) or (
        candidate["truncated"] and not reference["truncated"]
    ):
        return False
    left = _rows(candidate, columns, metric)
    wanted = _rows(reference, columns, metric)
    if candidate.get("zero_is_no_row"):
        left, wanted = ([r for r in rows if r[columns.index(metric)]] for rows in (left, wanted))
    if len(left) > len(wanted):
        left = _summed(left, columns.index(metric))
    if len(left) != len(wanted):
        return False
    return _same_rows(wanted, left)


def _summed(rows: list[list[Any]], at: int) -> list[list[Any]]:
    """The rows with the values at `at` added up over rows that are otherwise the same."""
    groups: dict[str, list[Any]] = {}
    for row in rows:
        key = json.dumps(row[:at] + row[at + 1 :])
        if key in groups:
            # Rounded, or parts that cancel out would leave 1e-14 instead of 0.
            groups[key][at] = round(groups[key][at] + row[at], 6)
        else:
            groups[key] = list(row)
    return list(groups.values())


def same_table(
    reference: dict[str, Any], candidate: dict[str, Any], *, more_rows: bool = False
) -> bool:
    """Whether an SQL result has the reference's rows, in any order. Extra columns don't count, and
    with `more_rows` neither do extra rows.

    Claude names a calculated column as it likes, so columns are matched by what they hold. With
    `more_rows` and many columns of 0 and 1, that is slow unless the reference starts with a text
    or date column.
    """
    wanted, rows = _days(reference["rows"]), _days(candidate["rows"])
    if candidate["truncated"] or len(rows) < len(wanted):
        return False
    if len(rows) > len(wanted) and not more_rows:
        return False

    def fits(chosen: tuple[int, ...]) -> bool:
        """Whether the columns `chosen` for the reference's first ones can be completed."""
        if not _same_rows(
            [row[: len(chosen)] for row in wanted], [[r[i] for i in chosen] for r in rows]
        ):
            return False
        if len(chosen) == len(reference["columns"]):
            return True
        tried = []  # columns that hold the same are tried once, or many of them take minutes
        for i in range(len(candidate["columns"])):
            values = json.dumps([row[i] for row in rows])  # in Python, True == 1
            if i not in chosen and values not in tried:
                tried.append(values)
                if fits((*chosen, i)):
                    return True
        return False

    return fits(())


def _same_rows(wanted: list[list[Any]], rows: list[list[Any]]) -> bool:
    """Whether each wanted row has a row of its own with the same values."""
    left = list(rows)
    for row in wanted:
        found = next((i for i, other in enumerate(left) if same_values(row, other)), None)
        if found is None:
            return False
        del left[found]
    return True


# A day as `date_trunc` gives it, which is the same day as in a date column.
MIDNIGHT = re.compile(r"(\d{4}-\d\d-\d\d)[T ]00:00:00")


def _days(rows: list[list[Any]]) -> list[list[Any]]:
    def day(value: Any) -> Any:
        match = MIDNIGHT.fullmatch(value) if isinstance(value, str) else None
        return match[1] if match else value

    return [[day(value) for value in row] for row in rows]


def same_result(query: Query, old: dict[str, Any], new: dict[str, Any]) -> bool:
    """Whether one query gave the same result twice, such as on two lakes."""
    if "error" in old or "error" in new:
        return "error" in old and "error" in new
    if query.kind == Kind.EXPERIMENT:
        return same_values(*({key: r[key] for key in EXPERIMENT_KEYS} for r in (old, new)))
    if query.kind == Kind.SQL:
        return same_table(old, new)
    return old["truncated"] == new["truncated"] and all(
        same_rows(old, new, query.metrics, metric) for metric in query.metrics
    )


def same_values(a: Any, b: Any) -> bool:
    """Equal JSON values, numbers to a relative difference of 1e-9."""
    if isinstance(a, dict):
        return (
            isinstance(b, dict) and a.keys() == b.keys() and all(same_values(a[k], b[k]) for k in a)
        )
    if isinstance(a, list):
        return isinstance(b, list) and len(a) == len(b) and all(map(same_values, a, b))
    if isinstance(a, bool) or isinstance(b, bool):
        return a is b
    if isinstance(a, int | float) and isinstance(b, int | float):
        return math.isclose(a, b, rel_tol=1e-9)
    return a == b
