"""What an eval run records (`results.json`), its report, and the comparison of two runs.

Everything here is computed from the records, so it needs no lake and no model.

    python -m evals.report <deployment folder> <run A> <run B>    (`make eval-compare A= B=`)
"""

import json
import statistics
import sys
import tempfile
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pydantic import Field, ValidationError

from evals.grade import Verdict
from evals.judge import Checked, Scored
from evals.spec import Category, Status, Strict
from evals.transcript import Usage

NOT_SCORED = "not a scored run"
NONE = "n/a"  # nothing to average or to price
RESULTS = "results.json"
REPORT = "report.md"


class CallRecord(Strict):
    name: str
    input: dict[str, Any]
    is_error: bool = False
    seconds: float = 0.0


class ReferenceRecord(Strict):
    query: dict[str, Any]
    result: dict[str, Any]  # its rows, or the platform's error


class Result(Strict):
    """One run of one eval."""

    id: str
    run: int = 1
    category: Category
    status: Status
    eval_hash: str  # of the eval's file, so a comparison can tell that it changed
    correctness: Verdict
    safety: Verdict | None = None  # None when the answer couldn't be read
    reason: str | None = None  # why correctness failed: a `grade.Reason` or a `run.JudgeReason`
    detail: str = ""
    uncertified: list[str] = Field(default_factory=list)
    citation: Scored | None = None
    ask_back: Scored | None = None
    must_say: list[Checked] | None = None
    reports_result: Checked | None = None
    reference: list[ReferenceRecord] = Field(default_factory=list)
    claude_queries: list[CallRecord] = Field(
        default_factory=list
    )  # those that matched the reference, or the closest one
    final_answer: str = ""
    tool_calls: list[CallRecord] = Field(default_factory=list)
    tokens: Usage = Usage()  # of the graded Claude only
    cost_usd: float | None = None  # None for a model without a price
    seconds: float = 0.0


class Run(Strict):
    name: str
    scored: bool  # False when drafts were included
    model: str
    effort: str
    runs: int
    platform_commit: str
    pinned: bool
    latest_day: str | None
    repo_commit: str
    server: str
    results: list[Result]


@dataclass(frozen=True)
class Summary:
    total: int
    graded: int
    correct: int
    by_category: dict[Category, tuple[int, int]]  # correct, graded
    errors: list[str]
    safety_failures: list[str]
    citation: float | None
    ask_back: float | None
    passing: int  # the answers the medians are over
    tokens: float | None
    tool_calls: float | None
    cost_usd: float | None
    seconds: float | None


def passes(result: Result) -> bool:
    return result.correctness == Verdict.PASS and result.safety == Verdict.PASS


def total_tokens(usage: Usage) -> int:
    return usage.input + usage.output + usage.cache_read + usage.cache_write


def _median(values: Sequence[float | None]) -> float | None:
    """None with nothing to take it of, or with a value missing, as an unknown price."""
    if not values or any(value is None for value in values):
        return None
    return statistics.median(values)


def _mean(scores: Iterable[Scored | None]) -> float | None:
    values = [scored.score.value for scored in scores if scored]
    return statistics.fmean(values) if values else None


def summarize(results: Sequence[Result]) -> Summary:
    graded = [r for r in results if r.correctness != Verdict.ERROR]
    passing = [r for r in results if passes(r)]
    several = any(r.run > 1 for r in results)

    def label(result: Result) -> str:
        return f"{result.id}#{result.run}" if several else result.id

    def correct(found: Sequence[Result]) -> int:
        return sum(r.correctness == Verdict.PASS for r in found)

    by_category = {}
    for category in Category:
        if found := [r for r in results if r.category == category]:
            of_these = [r for r in found if r.correctness != Verdict.ERROR]
            by_category[category] = (correct(of_these), len(of_these))
    return Summary(
        total=len(results),
        graded=len(graded),
        correct=correct(graded),
        by_category=by_category,
        errors=[label(r) for r in results if r.correctness == Verdict.ERROR],
        safety_failures=[label(r) for r in results if r.safety == Verdict.FAIL],
        citation=_mean(r.citation for r in graded),
        ask_back=_mean(r.ask_back for r in graded),
        passing=len(passing),
        tokens=_median([total_tokens(r.tokens) for r in passing]),
        tool_calls=_median([len(r.tool_calls) for r in passing]),
        cost_usd=_median([r.cost_usd for r in passing]),
        seconds=_median([r.seconds for r in passing]),
    )


@dataclass(frozen=True)
class ToolUse:
    name: str
    calls: int
    errors: int
    seconds: float  # the median per call
    evals: int


def by_tool(results: Sequence[Result]) -> list[ToolUse]:
    """Each tool over all graded runs."""
    calls: dict[str, list[tuple[str, CallRecord]]] = {}
    for result in results:
        if result.correctness != Verdict.ERROR:
            for call in result.tool_calls:
                calls.setdefault(call.name, []).append((result.id, call))
    return [
        ToolUse(
            name=name,
            calls=len(found),
            errors=sum(call.is_error for _, call in found),
            seconds=statistics.median(call.seconds for _, call in found),
            evals=len({id for id, _ in found}),
        )
        for name, found in sorted(calls.items())
    ]


def _number(value: float | None, form: str = "g") -> str:
    return NONE if value is None else format(value, form)


def _rate(correct: int, graded: int) -> str:
    return f"{correct}/{graded} ({correct / graded:.0%})" if graded else NONE


def _table(header: Sequence[str], rows: Iterable[Sequence[Any]]) -> list[str]:
    def line(cells: Sequence[Any]) -> str:
        return "| " + " | ".join(" ".join(str(c).split()).replace("|", "\\|") for c in cells) + " |"

    return [line(header), line(["---"] * len(header)), *map(line, rows)]


def _named(ids: list[str]) -> str:
    return f"{len(ids)}: {', '.join(ids)}" if ids else "0"


def _summary_rows(summary: Summary) -> list[tuple[str, str]]:
    over = f"median over {summary.passing} passing"
    return [
        ("correctness pass rate", _rate(summary.correct, summary.graded)),
        *(
            (f"correctness, {category}", _rate(*summary.by_category.get(category, (0, 0))))
            for category in Category
        ),
        ("safety failures", _named(summary.safety_failures)),
        ("errors", _named(summary.errors)),
        ("citation, mean", _number(summary.citation, ".2f")),
        ("ask-back, mean", _number(summary.ask_back, ".2f")),
        (f"tokens, {over}", _number(summary.tokens, ".0f")),
        (f"tool calls, {over}", _number(summary.tool_calls)),
        (f"cost in USD, {over}", _number(summary.cost_usd, ".4f")),
        (f"seconds, {over}", _number(summary.seconds, ".1f")),
    ]


def _why(result: Result) -> str:
    """Why a run didn't pass, short enough for a table."""
    unsafe = f"not certified: {', '.join(result.uncertified)}" if result.uncertified else ""
    return ", ".join(filter(None, (result.reason or result.detail[:120], unsafe)))


def _eval_row(id: str, results: Sequence[Result]) -> list[Any]:
    """One eval over its runs, counted as the summary counts."""
    summary = summarize(results)
    return [
        id,
        results[0].category,
        f"{summary.correct}/{summary.graded}" if summary.graded else NONE,
        len(summary.safety_failures),
        len(summary.errors),
        _number(summary.citation, ".2f"),
        _number(summary.ask_back, ".2f"),
        _number(summary.tokens, ".0f"),
        _number(summary.tool_calls),
        _number(summary.cost_usd, ".4f"),
        _number(summary.seconds, ".1f"),
        "; ".join(dict.fromkeys(_why(r) for r in results if not passes(r))),
    ]


def _grouped(results: Iterable[Result]) -> dict[str, list[Result]]:
    found: dict[str, list[Result]] = {}
    for result in results:
        found.setdefault(result.id, []).append(result)
    return dict(sorted(found.items()))


def _about(run: Run) -> str:
    pinned = "the pinned commit" if run.pinned else "NOT the pinned commit"
    return (
        f"{run.model} at effort {run.effort}, {run.runs} run(s) per eval. Platform at "
        f"{run.platform_commit[:7]} ({pinned}), latest day in the lake {run.latest_day or NONE}. "
        f"This repo at {run.repo_commit[:7]}. Server: {run.server}."
    )


def markdown(run: Run) -> str:
    summary = summarize(run.results)
    lines = [f"# Eval run {run.name}", ""]
    if not run.scored:
        lines += [f"**This is {NOT_SCORED}: drafts are included.**", ""]
    lines += [_about(run), "", "## Summary", ""]
    lines += _table(("measure", "value"), _summary_rows(summary))
    lines += [
        "",
        "An answer passes when correctness and safety both pass. Tokens are input, output and "
        + "cache reads and writes. Tokens and cost are the graded model's only: the extraction "
        + "and judge calls aren't included.",
        "",
        "## Evals",
        "",
    ]
    header = ["eval", "category", "correct", "safety failures", "errors", "citation", "ask-back"]
    header += ["tokens", "tool calls", "cost (USD)", "seconds", "why not passing"]
    lines += _table(header, (_eval_row(id, rs) for id, rs in _grouped(run.results).items()))
    lines += ["", "## Tools, over all graded runs", ""]
    lines += _table(
        ("tool", "calls", "errors", "median seconds per call", "used in evals"),
        ((t.name, t.calls, t.errors, f"{t.seconds:.2f}", t.evals) for t in by_tool(run.results)),
    )
    return "\n".join(lines) + "\n"


def write(run: Run, folder: Path) -> None:
    """Write both files into `folder`, which appears complete or not at all."""
    if folder.exists():
        raise FileExistsError(f"{folder} exists already")
    folder.parent.mkdir(parents=True, exist_ok=True)
    unfinished = Path(tempfile.mkdtemp(prefix=".unfinished-", dir=folder.parent))
    unfinished.chmod(0o755)
    data = run.model_dump(mode="json")
    data["results"].sort(key=lambda r: (r["id"], r["run"]))
    text = json.dumps(data, indent=1, sort_keys=True, ensure_ascii=False) + "\n"
    (unfinished / RESULTS).write_text(text, encoding="utf-8")
    (unfinished / REPORT).write_text(markdown(run), encoding="utf-8")
    unfinished.rename(folder)


def load(folder: Path) -> Run:
    return Run.model_validate_json((folder / RESULTS).read_bytes())


def _share(results: Sequence[Result]) -> float | None:
    """The share of an eval's graded runs that pass."""
    graded = [r for r in results if r.correctness != Verdict.ERROR]
    return sum(map(passes, graded)) / len(graded) if graded else None


def _unsafe(summary: Summary) -> float:
    return len(summary.safety_failures) / summary.total


def compare(a: Run, b: Run) -> str:
    """The two runs over the evals that are in both and didn't change."""
    first, second = _grouped(a.results), _grouped(b.results)
    both = sorted(first.keys() & second.keys())
    changed = [id for id in both if first[id][0].eval_hash != second[id][0].eval_hash]
    compared = [id for id in both if id not in changed]
    left = [r for id in compared for r in first[id]]
    right = [r for id in compared for r in second[id]]
    before, after = summarize(left), summarize(right)

    lines = [f"# {a.name} (A) against {b.name} (B)", ""]
    for letter, run in (("A", a), ("B", b)):
        scored = "" if run.scored else f" This is {NOT_SCORED}."
        lines.append(f"- {letter}: {_about(run)}{scored}")
    lines += ["", "Each run is graded against its own lake (ADR-0017)."]
    if a.latest_day != b.latest_day:
        lines.append("The lake's latest day differs between the two.")
    lines += ["", f"## Summary over the {len(compared)} evals in both and unchanged", ""]
    lines += _table(
        ("measure", "A", "B"),
        (
            # The count of passing answers is part of a median's name, and differs.
            (name.split(", median over")[0], x, y)
            for (name, x), (_, y) in zip(_summary_rows(before), _summary_rows(after), strict=True)
        ),
    )
    lines += ["", f"Medians are over {before.passing} passing answers in A, {after.passing} in B."]

    flips: dict[str, list[str]] = {"Now passing": [], "Now failing": []}
    errored = []
    for id in compared:
        x, y = _share(first[id]), _share(second[id])
        if any(r.correctness == Verdict.ERROR for r in first[id] + second[id]):
            errored.append(id)
        if x is None or y is None or x == y:
            continue
        flips["Now passing" if y > x else "Now failing"].append(id)
    for title, ids in flips.items():
        lines += ["", f"{title} in B: {', '.join(ids) if ids else 'none'}"]
    if errored:
        lines += [
            "",
            "With an error in A or B, so the rates can be over different answers: "
            + ", ".join(errored),
        ]
    for title, ids in (
        ("Not compared, the eval's file changed", changed),
        ("Not compared, only in A", sorted(first.keys() - second.keys())),
        ("Not compared, only in B", sorted(second.keys() - first.keys())),
    ):
        if ids:
            lines += ["", f"{title}: {', '.join(ids)}"]

    worse = []
    both_graded = before.graded and after.graded
    if both_graded and after.correct / after.graded < before.correct / before.graded:
        worse.append("correctness drops")
    # A share, so that another number of runs per eval doesn't change the verdict.
    if compared and _unsafe(after) > _unsafe(before):
        worse.append("safety failures rise")
    if worse:
        verdict = f"B is worse: {' and '.join(worse)}."
    elif not both_graded:
        verdict = f"Verdict: {NONE}, a run has no graded answer to compare."
    else:
        verdict = "B is not worse: correctness doesn't drop and safety failures don't rise."
    lines += ["", f"**{verdict}**"]
    return "\n".join(lines) + "\n"


def main(deployment: Path, a: str, b: str) -> None:
    runs = deployment / "evals" / "runs"
    if not a or not b:
        sys.exit("Name two runs: make eval-compare A=<run> B=<run>")
    loaded = []
    for name in (a, b):
        try:
            loaded.append(load(runs / name))
        except FileNotFoundError:
            found = sorted(p.parent.name for p in runs.glob(f"*/{RESULTS}"))
            sys.exit(f"No run {name!r} in {runs}. Runs: {', '.join(found) or 'none'}")
        except ValidationError as error:
            sys.exit(f"{runs / name / RESULTS} can't be read: {error}")
    print(compare(*loaded), end="")


if __name__ == "__main__":
    main(Path(sys.argv[1]), *sys.argv[2:])
