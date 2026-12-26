"""Run the evals and record the run (`make eval`).

For each eval and run: ask Claude, run the reference queries on the same lake, extract, grade and
judge. Transcripts go to data/transcripts/<name>/ as each run finishes. results.json and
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
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any

import yaml
from anthropic import Anthropic, AsyncAnthropic
from mcp import StdioServerParameters

from evals import reference, report
from evals.agent import (
    EFFORT,
    MODEL,
    NO_CREDENTIALS,
    has_credentials,
    platform_server,
    run_question,
)
from evals.extract import Extraction, ExtractionError, extract
from evals.grade import TOOLS, Reason, Verdict, grade, queries
from evals.judge import Judgement, Score, describe_sources, judge
from evals.platform import LATEST_DAY, ROOT, Platform, PlatformError, find
from evals.spec import (
    BEHAVIOUR_DIR,
    Eval,
    EvalError,
    ExperimentQuery,
    MetricsQuery,
    Status,
    load_evals,
)
from evals.transcript import ModelRequest, Outcome, ToolCall, Transcript

CONCURRENCY = 4  # eval runs at a time


@dataclass(frozen=True)
class Price:
    """USD per million tokens."""

    input: float
    output: float
    cache_write: float  # the 5-minute one: the agent runner asks for no longer one
    cache_read: float


# From https://platform.claude.com/docs/en/about-claude/pricing, checked 2026-12-25.
PRICES = {
    "claude-opus-5-6": Price(4, 20, 5, 0.20),
    "claude-opus-5-5": Price(4, 20, 5, 0.20),
    "claude-sonnet-5-6": Price(2, 10, 2.50, 0.10),
    "claude-sonnet-5-5": Price(2, 10, 2.50, 0.10),
    "claude-haiku-5-5": Price(0.10, 0.50, 0.125, 0.01),
    "claude-haiku-4-5": Price(1, 5, 1.25, 0.10),
}
# Models that charge more for a long prompt: above this many prompt tokens (cache reads and writes
# among them), the whole request has these prices.
LONG_PROMPTS = {"claude-haiku-5-5": (100_000, Price(0.50, 2.50, 0.625, 0.05))}


class JudgeReason(StrEnum):
    """Why correctness failed although the gate on the query passed (ADR-0017, ADR-0022)."""

    MUST_SAY = "must_say"
    REPORTS_RESULT = "reports_result"
    NO_SOURCE = "no_source"


def cost(model: str, requests: Sequence[ModelRequest]) -> float | None:
    """What the graded model's requests cost in USD, or None for a model without a price."""
    if model not in PRICES:
        return None
    total = 0.0
    for request in requests:
        used = request.usage
        price = PRICES[model]
        if model in LONG_PROMPTS:
            limit, long = LONG_PROMPTS[model]
            if used.input + used.cache_read + used.cache_write > limit:
                price = long
        total += (
            used.input * price.input
            + used.output * price.output
            + used.cache_write * price.cache_write
            + used.cache_read * price.cache_read
        )
    return total / 1_000_000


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
    calls = [c for c in transcript.tool_calls if c.name in TOOLS.values() and not c.is_error]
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
        name=call.name, input=call.input, is_error=call.is_error, seconds=call.seconds
    )


@dataclass(frozen=True)
class Harness:
    """What every eval run of one eval run shares."""

    platform: Platform
    server: StdioServerParameters
    model: str
    agent: AsyncAnthropic
    grader: Anthropic
    transcripts: Path


def _saved(query: MetricsQuery | ExperimentQuery, result: dict[str, Any]) -> dict[str, Any]:
    """A reference result as it is recorded."""
    # The SQL holds paths of this machine, and would differ between runs.
    saved = {key: value for key, value in result.items() if key != "sql"}
    # Without an order_by the rows come back in any order, and two runs wouldn't diff cleanly.
    if "rows" in saved and not query.order_by:
        saved["rows"] = sorted(saved["rows"], key=json.dumps)
    return saved


def _grade(harness: Harness, eval: Eval, transcript: Transcript) -> dict[str, Any]:
    """The fields of the record that grading and the judge give. It blocks."""
    wanted = queries(eval)
    metrics, results = reference.run(harness.platform, wanted)
    extraction, unread = None, ""
    if transcript.outcome != Outcome.ERROR:
        try:
            extraction = extract(harness.grader, eval.question, transcript.final_text)
        except ExtractionError as error:
            unread = str(error)
    graded = grade(eval, transcript, extraction, metrics, results)
    fields: dict[str, Any] = {
        "correctness": graded.correctness,
        "safety": graded.safety,
        "reason": graded.reason,
        "detail": ": ".join(filter(None, (graded.detail, unread))),
        "uncertified": graded.uncertified,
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
        judgement = judge(harness.grader, eval, transcript.final_text, results, sources)
    except Exception as error:  # noqa: BLE001 - keeps what the gates found, safety above all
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


async def _run_one(harness: Harness, eval: Eval, number: int, eval_hash: str) -> report.Result:
    """One run of one eval. Its failure is its own record, and never stops the others."""
    fields: dict[str, Any] = {
        "id": eval.id,
        "run": number,
        "category": eval.category,
        "status": eval.status,
        "eval_hash": eval_hash,
    }
    try:
        transcript = await run_question(
            eval.question, harness.server, model=harness.model, client=harness.agent
        )
        fields |= {
            "final_answer": transcript.final_text,
            "tool_calls": [_record(c) for c in transcript.tool_calls],
            "tokens": transcript.total_usage,
            "cost_usd": cost(harness.model, transcript.requests),
            "seconds": transcript.seconds,
        }
        path = harness.transcripts / f"{eval.id}.{number}.json"
        path.write_text(transcript.model_dump_json(indent=1) + "\n", encoding="utf-8")
        fields |= await asyncio.to_thread(_grade, harness, eval, transcript)
        result = report.Result(**fields)
    except Exception as error:  # noqa: BLE001
        failed = {"correctness": Verdict.ERROR, "detail": f"{type(error).__name__}: {error}"}
        result = report.Result(**fields | failed)
    safety = "" if result.safety != Verdict.FAIL else ", safety fail"
    print(f"{eval.id}#{number}: {result.correctness}{safety}", flush=True)
    return result


async def run_all(
    harness: Harness, evals: list[Eval], runs: int, hashes: dict[str, str]
) -> list[report.Result]:
    """Every eval `runs` times, at most CONCURRENCY at once, in the order of the evals."""
    slots = asyncio.Semaphore(CONCURRENCY)

    async def limited(eval: Eval, number: int) -> report.Result:
        async with slots:
            return await _run_one(harness, eval, number, hashes[eval.id])

    try:
        return await asyncio.gather(
            *(limited(eval, number) for eval in evals for number in range(1, runs + 1))
        )
    except asyncio.CancelledError:  # Ctrl-C
        # A grading runs in a thread, which can't be stopped: asyncio waits for it before it
        # gives up, and an API call can take minutes.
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


def _server_name(platform: Platform, server: StdioServerParameters) -> str:
    """The server's script, without this machine's path to the checkout."""
    return " ".join(arg.removeprefix(f"{platform.checkout}/") for arg in server.args)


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


def _options(argv: Sequence[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="make eval")
    parser.add_argument("deployment", type=Path)
    parser.add_argument("--model", default=MODEL)
    parser.add_argument("--runs", type=_positive, default=1)
    parser.add_argument("--limit", type=_positive)
    parser.add_argument("--only", default="", help="eval ids, separated by commas")
    parser.add_argument("--drafts", nargs="?", type=_switch, const=True, default=False)
    parser.add_argument("--name", type=_folder_name)
    return parser.parse_args(argv)


def main(
    argv: Sequence[str],
    agent: AsyncAnthropic | None = None,
    grader: Anthropic | None = None,
) -> None:
    """`agent` and `grader` are the clients for the graded model and for grading."""
    args = _options(argv)
    deployment: Path = args.deployment
    if not deployment.is_dir():
        sys.exit(f"No deployment folder: {deployment}")
    only = [id.strip() for id in args.only.split(",") if id.strip()]
    try:
        evals = select(load_evals(deployment), only, args.drafts, args.limit)
    except (EvalError, NothingToRun) as error:
        sys.exit(str(error))
    agent = agent or AsyncAnthropic()
    if not has_credentials(agent):
        sys.exit(NO_CREDENTIALS)

    name = args.name or f"{dt.datetime.now():%Y-%m-%d-%H%M%S}-{args.model}"
    folder = deployment / "evals" / "runs" / name
    transcripts = ROOT / "data" / "transcripts" / name
    for taken in (folder, transcripts):
        if taken.exists():
            sys.exit(f"{taken} exists already. Choose another NAME, or delete it.")
    try:
        platform = find(deployment)
        latest_day = platform.run(LATEST_DAY)
    except PlatformError as error:
        sys.exit(str(error))
    pinned = yaml.safe_load((deployment / "source.yaml").read_text())["commit"]
    server = platform_server(platform)
    repo_commit, uncommitted = _commit(ROOT), _uncommitted(ROOT)
    hashes = file_hashes(deployment)
    transcripts.mkdir(parents=True)
    harness = Harness(platform, server, args.model, agent, grader or Anthropic(), transcripts)
    try:
        results = asyncio.run(run_all(harness, evals, args.runs, hashes))
    except KeyboardInterrupt:
        sys.exit(f"Interrupted: no results written. Finished runs' transcripts: {transcripts}")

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
        results=results,
    )
    places = {
        platform.data_dir: "<lake>",
        platform.checkout: "<platform>",
        ROOT: "<repo>",
        Path.home(): "~",
    }
    if report.write(run, folder, places) != run:  # something was removed: keep it here
        full = transcripts / "results.full.json"
        full.write_text(run.model_dump_json(indent=1) + "\n", encoding="utf-8")
    summary = report.summarize(results)
    if args.drafts:
        print(report.NOT_SCORED)
    if partial := report.partial(run):
        print(partial)
    print(f"correct {summary.correct}/{summary.graded}, ", end="")
    print(f"safety failures {len(summary.safety_failures)}, errors {len(summary.errors)}")
    print(f"report      {folder / report.REPORT}")
    print(f"transcripts {transcripts}")
    if summary.errors:
        sys.exit(1)


if __name__ == "__main__":
    main(sys.argv[1:])
