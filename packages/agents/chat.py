"""Chat with the copilot in Claude Code, and log what each question used (`make chat`, ADR-0039).

Claude Code gets the copilot's tools and nothing else, as in an eval run. It sends its telemetry
to a receiver in this process, on this machine only, which keeps numbers: Claude Code leaves the
question, the answer and the tools' inputs out, and the account's address and ids are dropped.

    python -m agents.chat <deployment folder> <setup> <user>
"""

import datetime as dt
import json
import shlex
import signal
import subprocess
import sys
import tempfile
import threading
from collections import Counter
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from copilot import query_log
from copilot import server as copilot
from evals.agent import EFFORT, MODEL, bad_setup
from evals.platform import ROOT, PlatformError, find

from agents import check, usage
from evals import claude

USAGE = ROOT / "data" / "usage.jsonl"
# Always the same folder, as Claude Code asks once per folder whether to trust it. It stays empty.
WORK = ROOT / "data" / "chat"
KINDS = ("user_prompt", "api_request", "tool_result", "assistant_response")
# What a shell may hold that changes where telemetry goes or what is in it, by the start of the name.
TELEMETRY = ("OTEL_", "BETA_TRACING_", "ENABLE_BETA_TRACING", "ENABLE_ENHANCED_TELEMETRY")
TOKENS = {
    "input": "input_tokens",
    "output": "output_tokens",
    "cache_read": "cache_read_tokens",
    "cache_write": "cache_creation_tokens",
}


@dataclass
class Question:
    """What one question used so far."""

    session: str
    start: dt.datetime
    end: dt.datetime
    models: set[str] = field(default_factory=set)
    requests: int = 0
    tool_calls: int = 0
    tokens: Counter[str] = field(default_factory=Counter)
    cost_usd: float = 0.0
    plan: dict[str, float | None] | None = None


class Log:
    """The numbers of one chat's questions, by Claude Code's id of the question.

    They are written when the chat ends: a small request about a question, such as one for the
    chat's title, can still come in after the next question.
    """

    def __init__(self, setup: str, folder: Path) -> None:
        self.setup = setup
        self.notes, self.plan = folder / "notes", folder / "plan.json"
        self.questions: dict[str, Question] = {}
        self.lock = threading.Lock()

    def add(self, body: dict[str, Any]) -> None:
        """One message of the telemetry (OTLP logs, in JSON). An event it can't read is left out."""
        for resource in body["resourceLogs"]:
            for record in (r for scope in resource["scopeLogs"] for r in scope["logRecords"]):
                try:
                    values = {
                        a["key"]: next(iter(a["value"].values())) for a in record["attributes"]
                    }
                    with self.lock:
                        self._event(values)
                except Exception:  # noqa: BLE001, S112 - the other events still count
                    continue

    def _event(self, event: dict[str, Any]) -> None:
        kind, id = event["event.name"], event.get("prompt.id")
        if id is None or kind not in KINDS:
            return
        time = dt.datetime.fromisoformat(event["event.timestamp"])
        asked = self.questions.setdefault(id, Question(event["session.id"], time, time))
        if kind == "assistant_response":
            asked.end = max(asked.end, time)
        elif kind == "tool_result":
            asked.tool_calls += 1
        elif kind == "api_request":
            tokens = {name: int(event.get(key, 0)) for name, key in TOKENS.items()}
            asked.cost_usd += float(event["cost_usd"])
            asked.tokens.update(tokens)
            asked.requests += 1
            asked.models.add(event["model"])
            asked.plan = self._plan()

    def _plan(self) -> dict[str, float | None] | None:
        """The percentages of the plan's limits that Claude Code last gave the status line."""
        try:
            return json.loads(self.plan.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None

    def _sent_back(self, session: str, id: str) -> int | None:
        """None if the check's notes can't be read: the other numbers still count."""
        try:
            return check.sent_back(self.notes, session, id)
        except (OSError, ValueError, AttributeError):
            return None

    def lines(self) -> list[dict[str, Any]]:
        """A line per question that Claude was asked, without its id."""
        return [
            {
                "time": q.start.isoformat(timespec="milliseconds"),
                "day": q.start.astimezone().date().isoformat(),
                "setup": self.setup,
                "models": sorted(q.models),
                "requests": q.requests,
                "tool_calls": q.tool_calls,
                "tokens": {name: q.tokens[name] for name in TOKENS},
                "cost_usd": round(q.cost_usd, 6),
                "seconds": round((q.end - q.start).total_seconds(), 1),
                "sent_back": self._sent_back(q.session, id),
                "plan": q.plan,
            }
            for id, q in self.questions.items()
            if q.requests
        ]


@contextmanager
def receiver(log: Log) -> Iterator[str]:
    """Take telemetry on this machine for as long as the chat runs. Gives the address."""

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            try:
                log.add(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
                status = 200
            except Exception:  # noqa: BLE001 - a broken message costs its numbers, nothing else
                status = 400
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", "2")
            self.end_headers()
            self.wfile.write(b"{}")

        def log_message(self, *_: Any) -> None:
            pass  # it would write into the chat's screen

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            yield f"http://127.0.0.1:{server.server_port}"
        finally:
            server.shutdown()


def environment(address: str) -> dict[str, str]:
    """As in an eval run, and with telemetry that goes to `address` only.

    Nothing the shell says about telemetry is passed on: it could send it elsewhere, or add the
    question, the answer or the tools' inputs.
    """
    kept = {k: v for k, v in claude.environment().items() if not k.startswith(TELEMETRY)}
    return kept | {
        "CLAUDE_CODE_ENABLE_TELEMETRY": "1",
        "OTEL_LOGS_EXPORTER": "otlp",
        "OTEL_EXPORTER_OTLP_PROTOCOL": "http/json",
        "OTEL_EXPORTER_OTLP_ENDPOINT": address,
        "OTEL_LOGS_EXPORT_INTERVAL": "1000",  # milliseconds
    }


def arguments(server: claude.Server, setup: str, folder: Path) -> list[str]:
    """How `claude` is started: with the server's tools and no others."""
    status = [sys.executable, "-I", str(Path(usage.__file__).resolve()), "status"]
    line = {"type": "command", "command": shlex.join([*status, str(folder / "plan.json")])}
    settings = {"statusLine": line}
    if setup == "checked":
        settings |= check.settings(folder / "notes", server.name)
    system = f"Today is {dt.date.today().isoformat()}."
    args = ["--model", MODEL, "--effort", EFFORT, "--system-prompt", system]
    return [*args, *claude.limits(server), "--settings", json.dumps(settings)]


def run(server: claude.Server, setup: str) -> int:
    """One chat, until the user ends it. Then its questions are logged."""
    WORK.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as temporary:
        folder = Path(temporary)
        log = Log(setup, folder)
        with receiver(log) as address:
            process = subprocess.Popen(
                [claude.COMMAND, *arguments(server, setup, folder)],
                cwd=WORK,
                env=environment(address),
            )
            # Ctrl-C and a closed window are the chat's to handle. The log is written after it.
            for name in (signal.SIGINT, signal.SIGHUP, signal.SIGTERM):
                signal.signal(
                    name, lambda number, _: number == signal.SIGTERM and process.terminate()
                )
            code = process.wait()
        lines = log.lines()
        try:
            for line in lines:
                query_log.append(USAGE, line)
        except OSError as error:
            print(f"Couldn't write {USAGE}: {error}", file=sys.stderr)
        else:
            print(f"{len(lines)} question(s) logged in {USAGE}. `make usage` sums them up.")
    return code


def main(deployment: Path, setup: str, user: str) -> None:
    if wrong := bad_setup(setup, "copilot"):
        sys.exit(wrong)
    try:
        claude.check_ready()
        # Its queries go to the user's own log, data/queries.jsonl.
        server = claude.Server(**copilot.command(deployment, find(deployment), user=user))
    except (claude.ClaudeError, PlatformError) as error:
        sys.exit(str(error))
    print(claude.USES_PLAN, file=sys.stderr)
    sys.exit(run(server, setup))


if __name__ == "__main__":
    main(Path(sys.argv[1]), *sys.argv[2:])
