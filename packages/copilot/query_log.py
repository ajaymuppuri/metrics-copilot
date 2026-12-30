"""A log of the queries behind the answers: one line of JSON each, without the result's rows
(ADR-0035).

A UI will read this file, so the names of the fields stay. `docs/claude-setup.md` explains them.
"""

import datetime as dt
import json
import os
import sys
import time
from pathlib import Path

from evals.platform import ROOT
from mcp import types

from copilot import verdicts
from copilot.profile import Profile

# Another file than data/queries.jsonl: the evals and the tests keep their queries apart.
VARIABLE = "COPILOT_QUERY_LOG"
# Errors of a metric query that was turned down before it ran, here or by the platform.
REFUSED = (
    "unknown_metric",
    "invalid_query",
    "invalid_date",
    "invalid_date_range",
    "not_a_select",
    "not_additive",
    verdicts.FAILED,
)


def path() -> Path:
    return Path(os.environ.get(VARIABLE) or ROOT / "data" / "queries.jsonl")


def append(file: Path, line: dict) -> None:
    """Add a line to a log that only its owner can read."""
    file.parent.mkdir(parents=True, exist_ok=True)
    # In one write to the end of the file, as several servers can run at once.
    opened = os.open(file, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
    try:
        os.write(opened, (json.dumps(line) + "\n").encode())
    finally:
        os.close(opened)


class Entry:
    """One query, from its start. `write` adds how it ended."""

    def __init__(self, tool: str, arguments: dict | None, profile: Profile) -> None:
        self.tool, self.arguments, self.profile = tool, arguments or {}, profile
        self.time = dt.datetime.now(dt.UTC).isoformat(timespec="milliseconds")
        self.start = time.perf_counter()

    def write(
        self,
        result: types.CallToolResult,
        *,
        refused: bool | None = None,
        engine: tuple[str, str] | None = None,
        sql: str | None = None,
    ) -> None:
        """`sql` where the result doesn't hold it. `refused` where the caller knows it. `engine`, with its version, only if the caller ran
        the query itself. Never raises: an answer doesn't depend on its log.
        """
        try:
            payload = _payload(result)
            error = payload.get("error", {}).get("code", "tool_error") if result.is_error else None
            if refused is None:
                refused = error in REFUSED
            name, version = engine or (None, None)
            line = {
                "time": self.time,
                "tool": self.tool,
                "user": self.profile.user,
                "team": self.profile.team,
                "status": "ok" if error is None else "refused" if refused else "failed",
                "error": error,
                "arguments": self.arguments,
                "sql": sql or (self.arguments if self.tool == "run_sql" else payload).get("sql"),
                "row_count": len(payload["rows"]) if "rows" in payload else None,
                "truncated": payload.get("truncated"),
                "warnings": [w["code"] for w in payload.get("warnings", [])],
                "seconds": round(time.perf_counter() - self.start, 3),
                "engine": name,
                "engine_version": version,
            }
            append(path(), line)
        except Exception as problem:  # noqa: BLE001 - whatever it is, the answer still goes out
            print(f"Couldn't write {path()}: {problem}", file=sys.stderr, flush=True)


def _payload(result: types.CallToolResult) -> dict:
    """What a result holds. The platform's server puts words in front of an error's JSON."""
    text = result.content[0].text
    try:
        payload = json.loads(text[text.index("{") :])
    except ValueError:
        return {}
    return payload if isinstance(payload, dict) else {}
