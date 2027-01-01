"""Check every eval's reference on the connected lake, without Claude (ADR-0016).

Draft or approved, it reads only, and no eval file is changed. `evals/README.md` says when a
reference passes.

    python -m evals.reference_check <deployment folder>    (`make references-check`)
"""

import sys
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from itertools import islice
from pathlib import Path
from typing import Any

from evals import reference
from evals.grade import same_rows, same_values, uncertified_names, unusable
from evals.platform import Platform, PlatformError, find
from evals.spec import Eval, EvalError, Kind, MetricsQuery, Query, Reference, load_evals

PROCESSES = 4  # calls into the platform at a time. Each loads its metrics first, in about 2 s
AT_LEAST = 20  # queries in one call, so that a small check makes only one


@dataclass
class Report:
    """What the check found, by eval id."""

    passed: list[str] = field(default_factory=list)
    failed: dict[str, str] = field(default_factory=dict)  # why
    rules: dict[str, str] = field(default_factory=dict)  # the rule, which nothing runs
    warnings: dict[str, str] = field(default_factory=dict)


def resting_on(wanted: Reference) -> list[Query]:
    """The queries whose results one reference rests on: none for `not_certified` and `rule`."""
    if wanted.kind in (Kind.METRICS, Kind.EXPERIMENT, Kind.SQL):
        return [wanted]
    if wanted.kind == Kind.DIFFER:
        # A query each: a metric written twice can't be asked for twice in one.
        return [
            MetricsQuery(metrics=[metric], start=wanted.start, end=wanted.end)
            for metric in wanted.differ
        ]
    return []


def _queries(wanted: Reference) -> list[Query]:
    """What the check has to run for one reference."""
    if wanted.kind == Kind.METRICS and wanted.where:
        # The second one shows whether the filters change anything.
        return [wanted, wanted.model_copy(update={"where": []})]
    return resting_on(wanted)


def _problem(
    wanted: Reference,
    queries: list[Query],
    results: list[dict[str, Any]],
    metrics: list[dict[str, Any]],
) -> str | None:
    """Why the reference fails, if it does."""
    if wanted.kind == Kind.NOT_CERTIFIED:
        others = uncertified_names(wanted.not_certified, metrics)
        certified = [word for word in wanted.not_certified if word not in others]
        return f"certified, so no reason to refuse: {', '.join(certified)}" if certified else None
    if wanted.kind == Kind.DIFFER:
        for query, result in zip(queries, results, strict=True):
            if problem := unusable(query, result):
                return f"the reference {problem}"
        if all(same_values(results[0]["rows"], result["rows"]) for result in results[1:]):
            return f"the same value for {', '.join(wanted.differ)}: nothing to ask back about"
        return None
    if problem := unusable(wanted, results[0]):
        return f"the reference {problem}"
    if wanted.kind == Kind.EXPERIMENT and len(results[0]["variants"]) < 2:
        return f"the reference has visitors in one variant only: {results[0]['variants'][0]['variant']}"
    return None


def _changes_nothing(query: MetricsQuery, filtered: dict, unfiltered: dict) -> bool:
    return "error" not in unfiltered and all(
        same_rows(filtered, unfiltered, query.metrics, metric) for metric in query.metrics
    )


def _run(platform: Platform, queries: list[Query]) -> tuple[list[dict], list[dict]]:
    """`reference.run`, with many queries split over a few calls into the platform at a time."""
    size = max(AT_LEAST, -(-len(queries) // PROCESSES))
    parts = [queries[i : i + size] for i in range(0, len(queries), size)] or [[]]
    with ThreadPoolExecutor(PROCESSES) as pool:
        ran = list(pool.map(lambda part: reference.run(platform, part), parts))
    return ran[0][0], [result for _, results in ran for result in results]


def check(platform: Platform, evals: Sequence[Eval]) -> Report:
    """Check the evals that have a reference."""
    evals = [e for e in evals if e.reference]
    queries = [query for e in evals for wanted in e.references for query in _queries(wanted)]
    metrics, results = _run(platform, queries)
    results = iter(results)
    report = Report()
    for e in evals:
        if e.reference[0].kind == Kind.RULE:
            report.rules[e.id] = e.reference[0].rule
            continue
        problems, warnings = [], []
        for number, wanted in enumerate(e.references, 1):
            ran = _queries(wanted)
            found = list(islice(results, len(ran)))
            which = f"query {number}: " if len(e.references) > 1 else ""
            if problem := _problem(wanted, ran, found, metrics):
                problems.append(which + problem)
            elif wanted.kind == Kind.METRICS and wanted.where and _changes_nothing(wanted, *found):
                warnings.append(f"{which}the same rows without its where")
        if warnings:
            report.warnings[e.id] = "; ".join(warnings)
        if problems:
            report.failed[e.id] = "; ".join(problems)
        else:
            report.passed.append(e.id)
    return report


def _line(label: str, id: str, text: str) -> str:
    return f"{label} {id}: {' '.join(text.split())}"  # MetricFlow's errors have many lines


def main(deployment: Path) -> None:
    if not deployment.is_dir():
        sys.exit(f"No deployment folder: {deployment}")
    try:
        evals = load_evals(deployment)
        if not any(e.reference for e in evals):
            print("No evals with a reference to check.")
            return
        report = check(find(deployment), evals)
    except (EvalError, PlatformError) as error:
        sys.exit(str(error))
    for label, found in (
        ("FAIL", report.failed),
        ("WARN", report.warnings),
        ("RULE", report.rules),
    ):
        for id, text in found.items():
            print(_line(label, id, text))
    print(f"{len(report.passed)} passed, {len(report.failed)} failed, {len(report.rules)} rule")
    if report.failed:
        sys.exit(1)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
