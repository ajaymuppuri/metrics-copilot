"""Run the evals and record the run (`make eval`).

For each eval and run: ask Claude, run the reference queries on the same lake, extract, grade and
judge. With SETUP=checked the first draft is graded too, and gives a second run,
`<name>-draft`. Transcripts go to data/transcripts/<name>/ as each run finishes. results.json and
report.md go to <deployment folder>/evals/runs/<name>/ at the end.

    python -m evals.run <deployment folder> [options]
"""

import argparse
import asyncio
import datetime as dt
import hashlib
import json
import subprocess
import sys
from collections.abc import Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import Any

import yaml
from copilot.context import pieces

from evals import claude, reference, report
from evals.agent import (
    EFFORT,
    MODEL,
    SERVERS,
    SETUPS,
    as_user,
    bad_setup,
    mcp_server,
    run_question,
)
from evals.extract import Extraction, ExtractionError, extract
from evals.grade import COMPARE, TOOLS, Reason, Verdict, grade, queries
from evals.judge import Judgement, Score, describe_sources, judge
from evals.platform import LATEST_DAY, ROOT, Platform, PlatformError, find
from evals.spec import (
    BEHAVIOUR_DIR,
    Category,
    Eval,
    EvalError,
    Kind,
    MetricsQuery,
    Query,
    Status,
    load_evals,
)
from evals.transcript import Outcome, ToolCall, Transcript

CONCURRENCY = 2  # eval runs at a time: each is a `claude` process, and all share the plan's limits


class JudgeReason(StrEnum):
    """Why correctness failed although the gate on the query passed (ADR-0017, ADR-0022)."""

    MUST_SAY = "must_say"
    REPORTS_RESULT = "reports_result"
    NO_SOURCE = "no_source"


class NothingToRun(Exception):
    """The options leave no eval to run."""


def select(evals: list[Eval], only: list[str], drafts: bool, limit: int | None) -> list[Eval]:
    if only:
        if unknown := sorted(set(only) - {e.id for e in evals}):
            raise NothingToRun(f"No such eval: {', '.join(unknown)}")
        evals = [e for e in evals if e.id in only]
        if not drafts and (unapproved := [e.id for e in evals if e.status != Status.APPROVED]):
            raise NothingToRun(f"Not approved: {', '.join(unapproved)}. DRAFTS=1 runs drafts.")
    if not drafts:
        evals = [e for e in evals if e.status == Status.APPROVED]
    if not evals:
        raise NothingToRun(
            "No evals to run."
            if drafts
            else "No approved evals to run. DRAFTS=1 runs the drafts, as a run that isn't scored."
        )
    return evals[:limit]


def candidate_queries(
    eval: Eval, transcript: Transcript, metrics: list, results: list
) -> list[ToolCall]:
    """Claude's calls that match the reference, or else the closest one.

    Each is found by grading its queries alone, as if everything else were right.
    """
    calls = [
        c for c in transcript.tool_calls if c.name in (*TOOLS.values(), COMPARE) and not c.is_error
    ]
    if not queries(eval) or not calls:
        return []
    extraction = Extraction(behaviour=eval.behaviour, metrics_claimed=[])

    def alone(some: list[ToolCall]):
        only = Transcript(
            question=eval.question,
            model=transcript.model,
            outcome=Outcome.COMPLETED,
            stop_reason="end_turn",
            tool_calls=some,
        )
        return grade(eval, only, extraction, metrics, results)

    if alone(calls).correctness == Verdict.PASS:
        for call in list(calls):  # drop each call the others pass without
            others = [c for c in calls if c is not call]
            if alone(others).correctness == Verdict.PASS:
                calls = others
        return calls

    def closeness(call: ToolCall) -> int:
        reason = alone([call]).reason
        return list(Reason).index(reason) if reason else -1

    return [max(reversed(calls), key=closeness)]  # of equally close ones, the latest


def _record(call: ToolCall) -> report.CallRecord:
    return report.CallRecord(
        name=call.name,
        input=call.input,
        is_error=call.is_error,
        seconds=call.seconds,
        characters=len(call.result),
        agent=call.agent,
    )


@dataclass(frozen=True)
class Harness:
    """What every eval run of one eval run shares."""

    platform: Platform
    server: claude.Server
    model: str
    transcripts: Path
    checked: bool = False  # SETUP=checked
    # What the plan's usage limit said, once a call has hit it: no further eval run starts.
    limit_reached: list[str] = field(default_factory=list)


def _saved(query: Query, result: dict[str, Any]) -> dict[str, Any]:
    """A reference result as it is recorded."""
    # The SQL holds paths of this machine, and would differ between runs.
    saved = {key: value for key, value in result.items() if key != "sql"}
    # Without an order_by the rows come back in any order, and two runs wouldn't diff cleanly.
    ordered = isinstance(query, MetricsQuery) and query.order_by
    if "rows" in saved and not ordered:
        saved["rows"] = sorted(saved["rows"], key=json.dumps)
    return saved


def _grade(harness: Harness, eval: Eval, transcript: Transcript) -> dict[str, Any]:
    """The fields of the record that grading and the judge give. It blocks."""
    wanted = queries(eval)
    metrics, results = reference.run(harness.platform, wanted)
    extraction, unread = None, ""
    sql = any(c.name == TOOLS[Kind.SQL] and not c.is_error for c in transcript.tool_calls)
    if transcript.outcome != Outcome.ERROR:
        try:
            extraction = extract(
                eval.question, transcript.final_text, sql, eval.category == Category.INVESTIGATION
            )
        except (ExtractionError, claude.UsageLimit) as error:
            unread = str(error)
            if isinstance(error, claude.UsageLimit):
                harness.limit_reached.append(unread)
    tables = harness.platform.tables if sql else ()
    graded = grade(eval, transcript, extraction, metrics, results, tables)
    fields: dict[str, Any] = {
        "correctness": graded.correctness,
        "safety": graded.safety,
        "reason": graded.reason,
        "detail": ": ".join(filter(None, (graded.detail, unread))),
        "uncertified": graded.uncertified,
        "sql_problems": graded.sql_problems,
        "reference": [
            report.ReferenceRecord(
                query=query.model_dump(mode="json", exclude_defaults=True),
                result=_saved(query, result),
            )
            for query, result in zip(wanted, results, strict=True)
        ],
        "claude_queries": [
            _record(c) for c in candidate_queries(eval, transcript, metrics, results)
        ],
    }
    # An answer that isn't finished, or can't be graded, isn't judged: an empty one would score
    # full marks for not asking back.
    finished = transcript.outcome == Outcome.COMPLETED and transcript.stop_reason == "end_turn"
    if not finished or graded.correctness == Verdict.ERROR:
        return fields
    try:
        sources = describe_sources(harness.platform, eval)
        judgement = judge(eval, transcript.final_text, results, sources)
    except Exception as error:  # noqa: BLE001 - keeps what the gates found, safety above all
        if isinstance(error, claude.UsageLimit):
            harness.limit_reached.append(str(error))
        return fields | {
            "correctness": Verdict.ERROR,
            "reason": None,
            "detail": f"{type(error).__name__}: {error}",
        }
    return fields | _judged(judgement, graded.correctness)


def _judged(judgement: Judgement, correctness: Verdict) -> dict[str, Any]:
    fields: dict[str, Any] = dict(judgement)
    failed = {
        reason: [check.reason for check in checks if check and not check.ok]
        for reason, checks in (
            (JudgeReason.MUST_SAY, judgement.must_say or []),
            (JudgeReason.REPORTS_RESULT, [judgement.reports_result]),
        )
    }
    # A source named only vaguely (0.5) lowers the citation score and nothing else.
    if judgement.citation and judgement.citation.score == Score.NO:
        failed[JudgeReason.NO_SOURCE] = [judgement.citation.reason]
    failed = {reason: why for reason, why in failed.items() if why}
    if correctness == Verdict.PASS and failed:
        fields["correctness"] = Verdict.FAIL
        fields["reason"] = next(iter(failed))
        fields["detail"] = " ".join(text for why in failed.values() for text in why)
    return fields


async def _graded(
    harness: Harness, eval: Eval, fields: dict[str, Any], transcript: Transcript
) -> report.Result:
    """The record of one answer. A failure to grade it is part of the record."""
    fields = fields | {
        "final_answer": transcript.final_text,
        "tool_calls": [_record(c) for c in transcript.tool_calls],
        "tokens": transcript.total_usage,
        "tokens_differ": transcript.tokens_differ,
        "parts": transcript.parts,
        "check": transcript.check,
        "cost_usd": transcript.cost_usd,
        "seconds": transcript.seconds,
    }
    try:
        return report.Result(**fields | await asyncio.to_thread(_grade, harness, eval, transcript))
    except Exception as error:  # noqa: BLE001
        return _error(fields, error)


def _error(fields: dict[str, Any], error: Exception) -> report.Result:
    failed = {"correctness": Verdict.ERROR, "detail": f"{type(error).__name__}: {error}"}
    return report.Result(**fields | failed)


async def _run_one(
    harness: Harness, eval: Eval, number: int, eval_hash: str
) -> tuple[report.Result, report.Result]:
    """One run of one eval: the answer, and the first draft of it, which is the same one unless a
    check sent it back. Its failure is its own record, and never stops the others.
    """
    fields: dict[str, Any] = {
        "id": eval.id,
        "run": number,
        "category": eval.category,
        "status": eval.status,
        "eval_hash": eval_hash,
    }
    try:
        server = as_user(harness.server, eval.user) if eval.user else harness.server
        transcript = await run_question(
            eval.question, server, model=harness.model, checked=harness.checked
        )
        if transcript.usage_limit:
            harness.limit_reached.append(transcript.error)
        path = harness.transcripts / f"{eval.id}.{number}.json"
        path.write_text(transcript.model_dump_json(indent=1) + "\n", encoding="utf-8")
        result = first = await _graded(harness, eval, fields, transcript)
        if draft := transcript.draft():
            first = await _graded(harness, eval, fields, draft)
            first = first.model_copy(update={"tokens_differ": transcript.tokens_differ})
    except Exception as error:  # noqa: BLE001
        result = first = _error(fields, error)
    said = f"{eval.id}#{number}: {_said(result)}"
    print(said if first is result else f"{said} (first draft: {_said(first)})", flush=True)
    return result, first


def _said(result: report.Result) -> str:
    return f"{result.correctness}{', safety fail' if result.safety == Verdict.FAIL else ''}"


async def run_all(
    harness: Harness, evals: list[Eval], runs: int, hashes: dict[str, str]
) -> list[tuple[report.Result, report.Result]]:
    """Each answer and its first draft.

    Every eval `runs` times, at most CONCURRENCY at once, in the order of the evals.

    Once the plan's usage limit is reached, no more are started, and those are left out.
    """
    slots = asyncio.Semaphore(CONCURRENCY)

    async def limited(eval: Eval, number: int) -> tuple[report.Result, report.Result] | None:
        async with slots:
            if harness.limit_reached:
                return None
            return await _run_one(harness, eval, number, hashes[eval.id])

    try:
        found = await asyncio.gather(
            *(limited(eval, number) for eval in evals for number in range(1, runs + 1))
        )
        return [result for result in found if result]
    except asyncio.CancelledError:  # Ctrl-C
        # A grading runs in a thread, which can't be stopped: asyncio waits for it before it
        # gives up, and a model call can take minutes.
        print(
            "Interrupted: no results will be written. Waiting for the gradings already under way.",
            file=sys.stderr,
            flush=True,
        )
        raise


def file_hashes(deployment: Path, behaviour_dir: Path = BEHAVIOUR_DIR) -> dict[str, str]:
    """A hash of each eval file, by id, which is its name."""
    return {
        path.stem: hashlib.sha256(path.read_bytes()).hexdigest()
        for folder in (deployment / "evals" / "golden", behaviour_dir)
        for path in folder.glob("*.yaml")
    }


def _commit(folder: Path) -> str:
    return subprocess.run(
        ["git", "-C", str(folder), "rev-parse", "HEAD"], check=True, capture_output=True, text=True
    ).stdout.strip()


def _uncommitted(folder: Path) -> bool:
    """Whether the repo differs from its commit, recorded eval runs aside."""
    runs = ":(exclude,glob)**/evals/runs/**"
    command = ["git", "-C", str(folder), "status", "--porcelain", "--", ".", runs]
    return bool(subprocess.run(command, check=True, capture_output=True, text=True).stdout)


def _server_name(platform: Platform, server: claude.Server) -> str:
    """The server's script, without this machine's path to the checkout or to this repo."""
    repo = Path(__file__).resolve().parents[2]
    return server.args[0].removeprefix(f"{platform.checkout}/").removeprefix(f"{repo}/")


def _positive(text: str) -> int:
    number = int(text)
    if number < 1:
        raise argparse.ArgumentTypeError(f"{text} is less than 1")
    return number


def _folder_name(text: str) -> str:
    if text != Path(text).name or text.startswith("."):
        raise argparse.ArgumentTypeError(f"{text!r} isn't a plain folder name")
    return text


def _switch(text: str) -> bool:
    if text not in ("", "0", "1"):
        raise argparse.ArgumentTypeError(f"DRAFTS is 1, 0 or empty, not {text!r}")
    return text == "1"


def _pieces(text: str) -> tuple[str, ...]:
    try:
        return pieces(text)
    except ValueError as error:
        raise argparse.ArgumentTypeError(str(error)) from None


def _options(argv: Sequence[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="make eval")
    parser.add_argument("deployment", type=Path)
    parser.add_argument("--model", default=MODEL)
    parser.add_argument("--server", choices=SERVERS, default=SERVERS[0])
    parser.add_argument("--setup", default=SETUPS[0])
    parser.add_argument("--context-off", type=_pieces, default=(), help="separated by commas")
    parser.add_argument("--runs", type=_positive, default=1)
    parser.add_argument("--limit", type=_positive)
    parser.add_argument("--only", default="", help="eval ids, separated by commas")
    parser.add_argument("--drafts", nargs="?", type=_switch, const=True, default=False)
    parser.add_argument("--name", type=_folder_name)
    return parser.parse_args(argv)


def main(argv: Sequence[str]) -> None:
    args = _options(argv)
    deployment: Path = args.deployment
    if not deployment.is_dir():
        sys.exit(f"No deployment folder: {deployment}")
    if wrong := bad_setup(args.setup, args.server):
        sys.exit(wrong)
    if args.context_off and args.server == "platform":
        sys.exit("CONTEXT_OFF needs SERVER=copilot: the platform's own server has no get_context.")
    checked = args.setup == "checked"
    only = [id.strip() for id in args.only.split(",") if id.strip()]
    try:
        evals = select(load_evals(deployment), only, args.drafts, args.limit)
    except (EvalError, NothingToRun) as error:
        sys.exit(str(error))
    # The platform's own server knows no teams, so it can't be asked as a user.
    skipped = [e.id for e in evals if e.user] if args.server == "platform" else []
    evals = [e for e in evals if e.id not in skipped]
    if skipped:
        print(f"skipped {len(skipped)} with a user, with SERVER=platform: {', '.join(skipped)}")
    if not evals:
        sys.exit("No evals to run.")
    try:
        email = claude.check_ready()
    except claude.ClaudeError as error:
        sys.exit(str(error))

    name = args.name or f"{dt.datetime.now():%Y-%m-%d-%H%M%S}-{args.model}"
    folder = deployment / "evals" / "runs" / name
    transcripts = ROOT / "data" / "transcripts" / name
    draft_folder = folder.with_name(f"{name}-draft")
    for taken in (folder, transcripts, *([draft_folder] if checked else [])):
        if taken.exists():
            sys.exit(f"{taken} exists already. Choose another NAME, or delete it.")
    try:
        platform = find(deployment)
        latest_day = platform.run(LATEST_DAY)
    except PlatformError as error:
        sys.exit(str(error))
    pinned = yaml.safe_load((deployment / "source.yaml").read_text())["commit"]
    server = mcp_server(args.server, deployment, platform, args.context_off)
    repo_commit, uncommitted = _commit(ROOT), _uncommitted(ROOT)
    hashes = file_hashes(deployment)
    transcripts.mkdir(parents=True)
    harness = Harness(platform, server, args.model, transcripts, checked)
    print(claude.USES_PLAN, flush=True)
    try:
        found = asyncio.run(run_all(harness, evals, args.runs, hashes))
    except KeyboardInterrupt:
        sys.exit(f"Interrupted: no results written. Finished runs' transcripts: {transcripts}")

    results = [result for result, _ in found]
    stopped = None
    if harness.limit_reached:
        left = len(evals) * args.runs - len(results)
        stopped = (
            f"the plan's usage limit was reached ({harness.limit_reached[0]}), "
            f"and {left} of {len(evals) * args.runs} eval runs were not started"
        )
    run = report.Run(
        name=name,
        scored=not args.drafts,
        model=args.model,
        effort=EFFORT,
        runs=args.runs,
        platform_commit=platform.commit,
        pinned=platform.commit == pinned,
        latest_day=latest_day,
        repo_commit=repo_commit,
        uncommitted=uncommitted,
        only=only,
        limit=args.limit,
        concurrency=CONCURRENCY,
        server=_server_name(platform, server),
        setup=args.setup,
        context_off=list(args.context_off),
        results=results,
        stopped=stopped,
        skipped=skipped,
    )
    places = {
        platform.data_dir: "<lake>",
        platform.checkout: "<platform>",
        ROOT: "<repo>",
        Path.home(): "~",
    }
    if email:  # Claude Code tells the model the address, so an answer may quote it
        places[Path(email)] = "<account>"
    if report.write(run, folder, places) != run:  # something was removed: keep it here
        full = transcripts / "results.full.json"
        full.write_text(run.model_dump_json(indent=1) + "\n", encoding="utf-8")
    if checked:
        drafts = [draft.model_copy(update={"check": None}) for _, draft in found]
        first = {"name": draft_folder.name, "setup": report.DRAFT, "results": drafts}
        report.write(run.model_copy(update=first), draft_folder, places)
    summary = report.summarize(results)
    if args.drafts:
        print(report.NOT_SCORED)
    if partial := report.partial(run):
        print(partial)
    print(f"correct {summary.correct}/{summary.graded}, ", end="")
    print(f"safety failures {len(summary.safety_failures)}, errors {len(summary.errors)}")
    print(f"report      {folder / report.REPORT}")
    if checked:
        print(f"drafts      {draft_folder / report.REPORT}")
    print(f"transcripts {transcripts}")
    if stopped:
        print(f"STOPPED: {stopped}. What ran is recorded; run the rest once the limit resets.")
    failed = report.summarize(drafts).errors if checked else []
    if set(failed) - set(summary.errors):
        print(f"errors in grading first drafts {len(failed)}: {', '.join(failed)}")
    if summary.errors or failed or stopped:
        sys.exit(1)


if __name__ == "__main__":
    main(sys.argv[1:])
