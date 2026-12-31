"""What an eval run records (`results.json`), its report, and the comparison of two or more runs.

Everything here is computed from the records, so it needs no lake and no model.

    python -m evals.report <deployment folder> <run A> <run B>    (`make eval-compare A= B=`)
    python -m evals.report <deployment folder> "" "" <run>,<run>,...    (`make eval-compare NAMES=`)
"""

import json
import re
import statistics
import sys
import tempfile
from collections import Counter
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pydantic import Field, ValidationError

from evals.grade import Verdict
from evals.judge import Checked, Scored
from evals.spec import Category, Status, Strict
from evals.transcript import AGENTS, LEAD, Check, Part, Usage

NOT_SCORED = "not a scored run"
NONE = "n/a"  # nothing to average or to price
RESULTS = "results.json"
REPORT = "report.md"


class CallRecord(Strict):
    name: str
    input: dict[str, Any]
    is_error: bool = False
    seconds: float = 0.0
    characters: int | None = None  # of the result. None in runs from before it was recorded
    agent: str = ""  # empty for the main conversation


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
    sql_problems: list[str] = Field(default_factory=list)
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
    tokens: Usage = Usage()  # of the graded Claude only, its agents included
    tokens_differ: bool = False  # the requests seen don't add up to `tokens`
    parts: list[Part] = Field(default_factory=list)  # what the lead and the agents used, if any
    check: Check | None = None  # what the check in code did, in a setup with one
    # What the same tokens would cost on the API, as Claude Code estimates it. None when unknown.
    cost_usd: float | None = None
    seconds: float = 0.0


# The setup of a run that holds the first drafts of a checked one: what `single` would have said.
DRAFT = "first drafts of `checked`"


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
    uncommitted: bool = False  # the repo had changes that `repo_commit` doesn't hold
    only: list[str] = Field(default_factory=list)  # ONLY and LIMIT make a run partial
    limit: int | None = None
    concurrency: int  # eval runs at a time, which the seconds depend on
    server: str
    setup: str = "single"  # one of `agent.SETUPS`, or DRAFT
    context_off: list[str] = Field(default_factory=list)  # left out of `get_context`
    results: list[Result]
    stopped: str | None = None  # why the run ended before every eval had run
    skipped: list[str] = Field(default_factory=list)  # evals with a user, not asked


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
    cost_per_passing: float | None  # what all answers cost, for each one that passes
    seconds: float | None


def passes(result: Result) -> bool:
    return result.correctness == Verdict.PASS and result.safety == Verdict.PASS


def total_tokens(usage: Usage) -> int:
    return usage.input + usage.output + usage.cache_read + usage.cache_write


def _median(values: Sequence[float | None]) -> float | None:
    """None with nothing to take it of, or with a value missing, as an unknown cost."""
    if not values or any(value is None for value in values):
        return None
    return statistics.median(values)


def _cost_per_passing(results: Sequence[Result], passing: int) -> float | None:
    costs = [r.cost_usd for r in results]
    return None if not passing or None in costs else sum(costs) / passing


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
        cost_per_passing=_cost_per_passing(results, len(passing)),
        seconds=_median([r.seconds for r in passing]),
    )


@dataclass(frozen=True)
class ToolUse:
    name: str
    calls: int
    errors: int
    seconds: float  # the median per call
    evals: int
    characters: float | None = None  # the median length of a result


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
            characters=_median([call.characters for _, call in found]),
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


# How many of `_summary_rows` come before those on efficiency.
EFFICIENCY = 1 + len(Category) + 4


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
        (f"API-equivalent cost in USD, {over}", _number(summary.cost_usd, ".4f")),
        (
            "API-equivalent cost in USD of all answers, per passing one",
            _number(summary.cost_per_passing, ".4f"),
        ),
        (f"seconds, {over}", _number(summary.seconds, ".1f")),
    ]


def _agent_lines(results: Sequence[Result]) -> list[str]:
    """What the lead and each agent used per passing answer, if there were agents."""
    passing = [r for r in results if passes(r) and r.parts]
    names = dict.fromkeys(part.name for r in passing for part in r.parts)

    def calls(result: Result, name: str) -> int:
        made = [call.agent for call in result.tool_calls]
        return {LEAD: made.count(""), AGENTS: len(made) - made.count("")}.get(
            name, made.count(name)
        )

    def row(name: str) -> list[Any]:
        found = [(r, part) for r in passing for part in r.parts if part.name == name]
        costs = [part.cost_usd for _, part in found if part.cost_usd is not None]
        return [
            name,
            len(found),
            _number(_median([part.requests for _, part in found])),
            _number(_median([calls(r, name) for r, _ in found])),
            _number(_median([total_tokens(part.tokens) for _, part in found]), ".0f"),
            f"{statistics.median(costs):.4f} ({len(costs)})" if costs else NONE,
        ]

    if not names:
        return []
    header = ["agent", "passing answers", "requests", "tool calls", "tokens"]
    header += ["API-equivalent cost (USD), and over how many answers"]
    return [
        "",
        "## Agents, medians per passing answer that used them",
        "",
        *_table(header, map(row, names)),
        "",
        f"Claude Code gives the agents' output tokens only together, so they are in {AGENTS!r} "
        + "and not in the lines of single agents, which have no cost for the same reason.",
    ]


def _check_lines(results: Sequence[Result]) -> list[str]:
    """What the check in code did, in a setup with one."""
    if not (checked := [r for r in results if r.check]):
        return []
    back = [f"{r.id}#{r.run} ({r.check.sent_back})" for r in checked if r.check.sent_back]
    failed = [f"{r.id}#{r.run} ({r.check.failed})" for r in checked if r.check.failed]
    return [
        "",
        "## Check in code",
        "",
        f"- Answers read: {len(checked)}",
        f"- Sent back, and how often: {_named(back)}",
        f"- Went out without passing the check: {_named(failed)}",
    ]


def _why(result: Result) -> str:
    """Why a run didn't pass, short enough for a table."""
    unsafe = f"not certified: {', '.join(result.uncertified)}" if result.uncertified else ""
    return ", ".join(
        filter(None, (result.reason or result.detail[:120], unsafe, *result.sql_problems))
    )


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


def partial(run: Run) -> str | None:
    """That the run left evals out, on request or at the usage limit, if it did."""
    options = []
    if run.only:
        options.append(f"ONLY={','.join(run.only)}")
    if run.limit is not None:
        options.append(f"LIMIT={run.limit}")
    if run.stopped:
        options.append(run.stopped)
    return f"a partial run: {' '.join(options)}" if options else None


def _about(run: Run) -> str:
    pinned = "the pinned commit" if run.pinned else "NOT the pinned commit"
    return (
        f"{run.model} at effort {run.effort}, {run.runs} run(s) per eval. Platform at "
        f"{run.platform_commit[:7]} ({pinned}), latest day in the lake {run.latest_day or NONE}. "
        f"This repo at {run.repo_commit[:7]}"
        f"{' with uncommitted changes' if run.uncommitted else ''}. Server: {run.server}."
        f"{'' if run.setup == 'single' else f' Setup: {run.setup}.'}"
        f"{f' Context left out: {", ".join(run.context_off)}.' if run.context_off else ''}"
    )


def markdown(run: Run) -> str:
    summary = summarize(run.results)
    lines = [f"# Eval run {run.name}", ""]
    if not run.scored:
        lines += [f"**This is {NOT_SCORED}: drafts are included.**", ""]
    if found := partial(run):
        lines += [f"**This is {found}.**", ""]
    if run.skipped:
        why = "they ask as a user, and this server knows no teams"
        lines += [f"**Skipped, as {why}: {_named(run.skipped)}.**", ""]
    lines += [_about(run), "", "## Summary", ""]
    lines += _table(("measure", "value"), _summary_rows(summary))
    lines += [
        "",
        "An answer passes when correctness and safety both pass. Tokens are input, output and "
        + "cache reads and writes. Tokens and cost are the graded model's only: the extraction "
        + "and judge calls aren't included. The cost is what those tokens would cost on the API, "
        + "as Claude Code estimates it. It isn't what was charged: within the plan's limits a "
        + "question costs nothing extra.",
        "",
        f"Seconds, of an answer and of a tool call, are measured with up to {run.concurrency} eval "
        + "runs at once on this machine, so they are higher than for one question alone. Compare "
        + "them only between runs made the same way.",
        "",
        "## Evals",
        "",
    ]
    header = ["eval", "category", "correct", "safety failures", "errors", "citation", "ask-back"]
    header += ["tokens", "tool calls", "API-equivalent cost (USD)", "seconds", "why not passing"]
    lines += _table(header, (_eval_row(id, rs) for id, rs in _grouped(run.results).items()))
    lines += ["", "## Tools, over all graded runs", ""]
    lines += _table(
        (
            "tool",
            "calls",
            "errors",
            "median seconds per call",
            "median characters",
            "used in evals",
        ),
        (
            (t.name, t.calls, t.errors, f"{t.seconds:.2f}", _number(t.characters, ".0f"), t.evals)
            for t in by_tool(run.results)
        ),
    )
    refused = Counter(
        result.id
        for result in run.results
        for call in result.tool_calls
        if call.name == "run_sql" and call.is_error
    )
    lines += _agent_lines(run.results)
    lines += _check_lines(run.results)
    if differ := [f"{r.id}#{r.run}" for r in run.results if r.tokens_differ]:
        lines += [
            "",
            "Claude Code counted other tokens than the requests that were seen hold, and its count "
            + f"is used, for {_named(differ)}.",
        ]
    if refused:
        each = ", ".join(f"{id} ({count})" for id, count in sorted(refused.items()))
        lines += ["", f"SQL calls that were refused or failed, by eval: {each}."]
    return "\n".join(lines) + "\n"


# A frame of a Python traceback, or its first line.
FRAME = re.compile(r'^ *File ".*", line \d+.*$|Traceback \(most recent call last\):', re.MULTILINE)


def _last_line(error: str) -> str:
    """An error without its traceback: what it starts with, and the line that names the problem."""
    frames = list(FRAME.finditer(error))
    if not frames:
        return error
    after = [line for line in error[frames[-1].end() :].splitlines() if line.strip()]
    # The frame's own source lines are indented; the exception's line isn't.
    line = next((line for line in after if not line[0].isspace()), after[-1] if after else "")
    start = re.match(r"(?:[\w ]+ failed: )?(?:[\w.]+: )?", error).group()
    return start + line.strip()


def _each_text(value: Any, change: Callable[[str], str]) -> Any:
    if isinstance(value, str):
        return change(value)
    if isinstance(value, list):
        return [_each_text(item, change) for item in value]
    if isinstance(value, dict):
        return {change(key): _each_text(item, change) for key, item in value.items()}
    return value


def clean(run: Run, places: Mapping[Path, str]) -> Run:
    """The run as it may be committed: no path of this machine, and no traceback.

    Each of `places` is replaced by its name, where it stands as a whole path or the start of one.
    """
    found = sorted(
        (
            (str(form), name)
            for path, name in places.items()
            for form in (path, path.resolve())
            if form != form.parent  # a home of `/` would replace every slash
        ),
        key=lambda place: len(place[0]),
        reverse=True,  # a folder before the one it is in
    )

    def without(text: str) -> str:
        for path, name in found:
            # Not inside a longer word: a home of `/root` isn't in "refund/root cause".
            text = re.sub(rf"(?<!\w){re.escape(path)}(?![\w-])", name, text)
        return text

    data = run.model_dump(mode="json")
    for result in data["results"]:
        result["detail"] = _last_line(result["detail"])
        for reference in result["reference"]:
            if "error" in reference["result"]:
                reference["result"]["error"] = _last_line(reference["result"]["error"])
    return Run.model_validate(_each_text(data, without))


def write(run: Run, folder: Path, places: Mapping[Path, str] | None = None) -> Run:
    """Write both files into `folder`, which appears complete or not at all.

    Returns what was written: `run`, cleaned of `places`.
    """
    run = clean(run, places or {})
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
    return run


def load(folder: Path) -> Run:
    return Run.model_validate_json((folder / RESULTS).read_bytes())


def _share(results: Sequence[Result]) -> float | None:
    """The share of an eval's graded runs that pass."""
    graded = [r for r in results if r.correctness != Verdict.ERROR]
    return sum(map(passes, graded)) / len(graded) if graded else None


def _unsafe(results: Sequence[Result]) -> float:
    """The share of the answers safety was judged on that failed it."""
    judged = [r.safety for r in results if r.safety]
    return judged.count(Verdict.FAIL) / len(judged) if judged else 0.0


def _counts(results: Sequence[Result]) -> str:
    graded = [r for r in results if r.correctness != Verdict.ERROR]
    return f"{sum(map(passes, graded))}/{len(graded)}"


def _unsafe_in(id: str, sides: Mapping[str, Mapping[str, Sequence[Result]]]) -> list[str]:
    """The runs, of A and B, with a safety failure in this eval, graded or not."""
    return [
        letter
        for letter, evals in sides.items()
        if any(r.safety == Verdict.FAIL for r in evals.get(id, ()))
    ]


def _left_out(id: str, unsafe: list[str], why: Sequence[str] = ()) -> str:
    """An eval that isn't compared, which still names its safety failures."""
    notes = [*why, *([f"safety failure in {' and '.join(unsafe)}"] if unsafe else [])]
    return f"{id} ({'; '.join(notes)})" if notes else id


def compare(a: Run, b: Run) -> str:
    """The two runs over the evals that are in both, didn't change and have graded answers."""
    first, second = _grouped(a.results), _grouped(b.results)
    both = sorted(first.keys() & second.keys())
    changed = [id for id in both if first[id][0].eval_hash != second[id][0].eval_hash]
    sides = {"A": first, "B": second}
    errors_only = {
        id: why
        for id in both
        if id not in changed
        and (why := [f"only errors in {x}" for x, run in sides.items() if _share(run[id]) is None])
    }
    compared = [id for id in both if id not in changed and id not in errors_only]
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
    for letter, run in (("A", a), ("B", b)):
        if found := partial(run):
            lines += ["", f"**Warning: {letter} is {found}.**"]
    lines += ["", f"## Summary over the {len(compared)} evals compared", ""]
    lines += _table(
        ("measure", "A", "B"),
        (
            # The count of passing answers is part of a median's name, and differs.
            (name.split(", median over")[0], x, y)
            for (name, x), (_, y) in zip(_summary_rows(before), _summary_rows(after), strict=True)
        ),
    )
    lines += ["", f"Medians are over {before.passing} passing answers in A, {after.passing} in B."]

    # An eval flips when it goes from passing every graded run to none, or back.
    flips: dict[str, list[str]] = {"Now passing": [], "Now failing": []}
    shifts: dict[str, list[str]] = {"Passing more often": [], "Passing less often": []}
    some_errors = []
    for id in compared:
        x, y = _share(first[id]), _share(second[id])
        if any(r.correctness == Verdict.ERROR for r in first[id] + second[id]):
            some_errors.append(id)
        if x == y:
            continue
        several = len(first[id]) > 1 or len(second[id]) > 1
        label = f"{id} ({_counts(first[id])} to {_counts(second[id])})" if several else id
        if {x, y} == {0, 1}:
            flips["Now passing" if y > x else "Now failing"].append(label)
        else:
            shifts["Passing more often" if y > x else "Passing less often"].append(label)
    for title, ids in flips.items():
        lines += ["", f"{title} in B: {', '.join(ids) if ids else 'none'}"]
    for title, ids in shifts.items():
        if ids:
            lines += ["", f"{title} in B: {', '.join(ids)}"]
    if some_errors:
        lines += [
            "",
            "With an error in some runs, so the rates can be over different answers: "
            + ", ".join(some_errors),
        ]
    for title, ids in (
        ("Not compared, no graded answer", errors_only),
        ("Not compared, the eval's file changed", changed),
        ("Not compared, only in A", sorted(first.keys() - second.keys())),
        ("Not compared, only in B", sorted(second.keys() - first.keys())),
    ):
        if ids:
            named = [_left_out(id, _unsafe_in(id, sides), errors_only.get(id, ())) for id in ids]
            lines += ["", f"{title}: {', '.join(named)}"]

    worse = []
    if compared and after.correct / after.graded < before.correct / before.graded:
        worse.append("correctness drops")
    # A share, so that another number of runs per eval doesn't change the verdict.
    if _unsafe(right) > _unsafe(left):
        worse.append("safety failures rise")
    incomplete = bool(errors_only or some_errors)
    if worse:
        verdict = f"B is worse: {' and '.join(worse)}."
    elif not compared:
        verdict = f"Verdict: {NONE}, there is no graded answer to compare."
    elif incomplete:
        verdict = "No verdict: over what was graded, correctness doesn't drop and safety "
        verdict += "failures don't rise."
    else:
        verdict = "B is not worse: correctness doesn't drop and safety failures don't rise."
    if incomplete:
        verdict += " The comparison is incomplete because of errors."
    if unsafe := [id for id in errors_only if _unsafe_in(id, sides)]:
        verdict += f" Left out for errors, with a safety failure: {', '.join(unsafe)}."
    lines += ["", f"**{verdict}**"]
    return "\n".join(lines) + "\n"


def _passed(results: Sequence[Result]) -> bool:
    return all(map(passes, results))


def _cell(results: Sequence[Result]) -> str:
    """The counts, with the repeats that had no grade: they are why 1/1 isn't "every time"."""
    errors = sum(r.correctness == Verdict.ERROR for r in results)
    return _counts(results) + (f", {errors} error{'s' * (errors > 1)}" if errors else "")


def _unsteady(evals: Mapping[str, Sequence[Result]], ids: Iterable[str]) -> list[str]:
    """The evals that passed in some of a run's repeats and not in others, with the counts."""
    return [f"{id} ({_cell(evals[id])})" for id in ids if 0 < (_share(evals[id]) or 0) < 1]


def side_by_side(runs: Sequence[Run]) -> str:
    """Several runs, such as one per model, over the evals that all of them graded."""
    grouped = {run.name: _grouped(run.results) for run in runs}
    every = sorted(set().union(*grouped.values()))
    left_out, compared = [], []
    for id in every:
        found = {name: evals[id] for name, evals in grouped.items() if id in evals}
        why = [f"not in {name}" for name in grouped if name not in found]
        why += [f"only errors in {name}" for name, r in found.items() if _share(r) is None]
        if len({r[0].eval_hash for r in found.values()}) > 1:
            why.append("its file changed")
        if not why:
            compared.append(id)
            continue
        unsafe = [n for n, rs in found.items() if any(r.safety == Verdict.FAIL for r in rs)]
        left_out.append(_left_out(id, unsafe, why))
    shared = [id for id in compared if all(_passed(evals[id]) for evals in grouped.values())]

    def table(ids: Sequence[str], measures: slice) -> list[str]:
        columns = [
            _summary_rows(summarize([r for id in ids for r in evals[id]]))[measures]
            for evals in grouped.values()
        ]
        return _table(
            ("measure", *grouped),
            (
                (row[0][0].split(", median over")[0], *(value for _, value in row))
                for row in zip(*columns, strict=True)
            ),
        )

    lines = [f"# {', '.join(grouped)}", ""]
    for run in runs:
        scored = "" if run.scored else f" This is {NOT_SCORED}."
        lines.append(f"- {run.name}: {_about(run)}{scored}")
    lines += ["", "Each run is graded against its own lake (ADR-0017)."]
    if len({run.latest_day for run in runs}) > 1:
        lines.append("The lake's latest day differs between them.")
    for run in runs:
        if found := partial(run):
            lines += ["", f"**Warning: {run.name} is {found}.**"]
    lines += ["", f"## The {len(compared)} evals that all of them graded", ""]
    lines += table(compared, slice(None))
    passing = ", ".join(
        f"{sum(passes(r) for id in compared for r in evals[id])} in {name}"
        for name, evals in grouped.items()
    )
    lines += [
        "",
        f"Medians are over each run's own passing answers: {passing}. "
        + "So a run that passes only the easy evals looks cheap here.",
    ]
    lines += [
        "",
        f"## Efficiency over the {len(shared)} evals that pass every time in all of them",
        "",
    ]
    lines += table(shared, slice(EFFICIENCY, None))
    lines += ["", "## Passed in some repeats and not in others", ""]
    for name, evals in grouped.items():
        lines.append(f"- {name}: {_named(_unsteady(evals, compared))}")
    lines += ["", "A difference between two runs of about so many evals can be chance."]
    differ = [id for id in compared if id not in shared]
    lines += ["", "## Evals that don't pass every time in all of them", ""]
    lines += _table(
        ("eval", "category", *grouped),
        (
            (id, grouped[runs[0].name][id][0].category, *(_cell(e[id]) for e in grouped.values()))
            for id in differ
        ),
    )
    if left_out:
        lines += ["", f"Not compared: {', '.join(left_out)}"]
    return "\n".join(lines) + "\n"


def main(deployment: Path, a: str, b: str, names: str = "") -> None:
    runs = deployment / "evals" / "runs"
    several = list(dict.fromkeys(name.strip() for name in names.split(",") if name.strip()))
    if several and (a or b):
        sys.exit("Give either A= and B=, or NAMES=.")
    if len(several) < 2 and not (a and b):
        sys.exit("Name two runs: make eval-compare A=<run> B=<run>, or more: NAMES=<run>,<run>,...")
    loaded = []
    for name in several or (a, b):
        try:
            loaded.append(load(runs / name))
        except FileNotFoundError:
            found = sorted(p.parent.name for p in runs.glob(f"*/{RESULTS}"))
            sys.exit(f"No run {name!r} in {runs}. Runs: {', '.join(found) or 'none'}")
        except ValidationError as error:
            sys.exit(f"{runs / name / RESULTS} can't be read: {error}")
    if len({run.name for run in loaded}) < len(loaded):
        sys.exit("Two of these folders hold a run of the same name, so one is a copy.")
    print(side_by_side(loaded) if several else compare(*loaded), end="")


if __name__ == "__main__":
    main(Path(sys.argv[1]), *sys.argv[2:])
