"""A web page on this computer to ask the copilot, through Claude Code (`make web`, ADR-0045).

The unmodified `claude` answers, signed in by its user with a plan. This server has no sign-in and
sees no password, token or key.

    python -m web.server <deployment folder> <user>

It listens on 127.0.0.1 only. As other websites in the same browser can reach that too, it takes
requests only for its own address, and questions only from its own page with a secret that is new
on each start.
"""

import asyncio
import datetime as dt
import hmac
import json
import os
import secrets
import signal
import sys
import threading
import time
import uuid
from collections.abc import Callable, Collection
from contextlib import suppress
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import duckdb
from agents.chat import USAGE
from copilot import query_log
from copilot import server as copilot
from copilot.context import ContextError, certified_metrics
from copilot.profile import users
from evals.agent import run_question
from evals.platform import ROOT, PlatformError, find
from evals.transcript import Outcome, Transcript, Usage

from evals import claude
from web import view
from web.charts import only_redraws
from web.threads import Threads, forget, remembered

FILES = {
    "/": ("index.html", "text/html"),
    "/page.js": ("page.js", "text/javascript"),
    "/page.css": ("page.css", "text/css"),
}
HEADERS = {
    "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self'; "
    "connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
    "X-Content-Type-Options": "nosniff",
    "Cross-Origin-Resource-Policy": "same-origin",
}
MAX_BODY = 20_000  # bytes
SIGN_OF_LIFE = 1.0  # seconds between two looks whether the page is still open
# Each question's own query log, until it is collected, in a folder for each running server.
LOGS = ROOT / "data" / "web-queries"
THREADS = ROOT / "data" / "web-threads"
WORK = ROOT / "data" / "web-work"  # stays empty: `claude` runs in it

GONE = "This conversation isn't there any more."
FORGOTTEN = (
    "Claude Code has deleted its copy of this conversation, as it does after a while, so Claude "
    "can't go on with it. You can still read it here. Start a new conversation to ask more."
)

# What Claude is told of the page with each question, besides what it gets in an eval.
NOTE = (
    "The page that shows your answer draws charts by itself, from the rows of your queries: lines "
    "or bars, and pies if the user asks for them. So never write a chart or code for one, such as "
    "Mermaid, and don't say that you can't draw one, or which one is shown. If the user asks for a chart, run the query it "
    "needs, also if its numbers are in the conversation already: one metric by one breakdown, "
    "without a limit, and for a pie by month or the like for at most three periods."
)

Emit = Callable[[dict[str, Any]], None]


def collect(folder: Path) -> None:
    """Add the questions' own logs to the user's. Also what a server wrote after its question was
    stopped, or what a crash left.
    """
    for file in sorted(folder.glob("*.jsonl")):
        for line in _lines(file):
            query_log.append(query_log.path(), line)
        file.unlink(missing_ok=True)


def collect_ended(logs: Path) -> None:
    """The same for servers that have ended. Another one may be running, for another user."""
    for folder in logs.glob("*"):
        try:
            os.kill(int(folder.name), 0)
            continue  # its server runs
        except ProcessLookupError:
            pass
        except (ValueError, OSError):
            continue  # not a server's folder, or another user's process
        collect(folder)
        with suppress(OSError):  # something else is in it, or another start was faster
            folder.rmdir()


def _lines(file: Path) -> list[dict[str, Any]]:
    found = []
    for line in file.read_text(encoding="utf-8").splitlines() if file.exists() else []:
        try:
            found.append(json.loads(line))
        except ValueError:
            continue  # cut off
    return found


def used(transcript: Transcript, asked: dt.datetime) -> dict[str, Any]:
    """The line for data/usage.jsonl: numbers only, with the fields `make chat` writes."""
    usage = transcript.total_usage
    names = ("input", "output", "cache_read", "cache_write")
    return {
        "time": asked.isoformat(timespec="milliseconds"),
        "day": asked.astimezone().date().isoformat(),
        "setup": "checked",
        "models": [transcript.model],
        "requests": len(transcript.requests),
        "tool_calls": len(transcript.tool_calls),
        "tokens": {name: getattr(usage, name) for name in names},
        "cost_usd": round(transcript.cost_usd, 6),
        "seconds": round(transcript.seconds, 1),
        "sent_back": transcript.check.sent_back if transcript.check else None,
        "plan": None,  # Claude Code gives it in a terminal only
    }


def spent(thread: dict[str, Any]) -> tuple[Usage, float]:
    """What Claude Code counted for the thread so far, as `run_question` takes it."""
    tokens, cost = thread["spent"] or ({}, 0.0)
    return Usage(**tokens), cost


class Asker:
    """Asks one question at a time, however many pages are open."""

    def __init__(
        self,
        server: claude.Server,
        logs: Path,
        threads: Threads,
        work: Path,
        usage: Path = USAGE,
        additive: Collection[str] = (),
    ) -> None:
        self.server, self.logs, self.threads = server, logs, threads
        self.work, self.usage = work, usage
        self.additive = additive  # the certified metrics that can be added up, for the pies
        self.busy = threading.Lock()
        self.stopped = False  # also while there is nothing to cancel yet
        self._stop: Callable[[], None] | None = None

    def ask(self, question: str, thread: dict[str, Any], emit: Emit) -> None:
        """Answer it and save it in its thread. The caller holds `busy`. `emit` raises OSError when
        the page is closed.
        """
        before = thread["session"]
        session = claude.Session(str(uuid.uuid4()), self.work, resume=before)
        asked, began = dt.datetime.now(dt.UTC), time.monotonic()
        shown = None
        try:
            transcript, log = asyncio.run(self._ask(question, thread, session, emit))
            if transcript:
                shown = self._answered(transcript, log, thread, session, asked)
        finally:
            shown = shown or {"type": "stopped", "seconds": time.monotonic() - began}
            notice = ""
            latest = self.threads.get(thread["id"])
            if latest and latest["session"] != before:
                # Another `make web` has answered in it meanwhile. Claude goes on from that one.
                thread |= {"session": latest["session"], "spent": latest["spent"]}
                shown["remembered"] = False
            try:
                self.threads.add(thread, question, asked, shown)
            except OSError as error:
                shown["remembered"] = False
                notice = f"This question couldn't be saved, so Claude won't remember it: {error}"
            # Of a question without an answer nothing stays: a follow-up goes on from the last one.
            keep = before if notice else thread["session"]
            for copy in {before, session.id} - {keep}:
                forget(copy)
        saved = self.threads.get(thread["id"])
        place = {"thread": saved and saved["id"], "turns": len(saved["turns"]) if saved else 1}
        emit(self.drawn(thread)[-1] | place | {"notice": notice})

    def drawn(self, thread: dict[str, Any]) -> list[dict[str, Any]]:
        return view.drawn(thread["turns"], self.additive)

    def redraw(self, question: str, thread: dict[str, Any], emit: Emit) -> None:
        """Another chart of the last numbers, without Claude. The caller holds `busy`."""
        shown = {"type": view.REDRAWN}
        try:
            self.threads.add(thread, question, dt.datetime.now(dt.UTC), shown)
            notice = ""
        except OSError as error:
            notice = f"This question couldn't be saved: {error}"
        place = {"thread": thread["id"], "turns": len(thread["turns"]), "notice": notice}
        emit(self.drawn(thread)[-1] | place)

    def _answered(
        self,
        transcript: Transcript,
        log: list[dict[str, Any]],
        thread: dict[str, Any],
        session: claude.Session,
        asked: dt.datetime,
    ) -> dict[str, Any]:
        if transcript.cost_usd is not None:
            query_log.append(self.usage, used(transcript, asked))
        known = [turn["shown"] for turn in thread["turns"] if turn["shown"].get("remembered")]
        shown = view.answer(transcript, log, known)
        shown["remembered"] = transcript.outcome == Outcome.COMPLETED
        if shown["remembered"]:
            tokens, cost = spent(thread)
            total = tokens + transcript.total_usage
            thread["spent"] = [total.model_dump(), cost + (transcript.cost_usd or 0.0)]
            thread["session"] = session.id
        return shown

    def stop(self) -> None:
        self.stopped = True
        if stop := self._stop:
            stop()

    async def _ask(
        self, question: str, thread: dict[str, Any], session: claude.Session, emit: Emit
    ) -> tuple[Transcript | None, list[dict[str, Any]]]:
        """What Claude did, None if it was stopped, and the question's lines of the query log."""
        loop = asyncio.get_running_loop()
        self.logs.mkdir(parents=True, exist_ok=True)
        collect(self.logs)
        log = self.logs / f"{uuid.uuid4()}.jsonl"
        server = replace(
            self.server, env=self.server.env | {query_log.VARIABLE: str(log.resolve())}
        )
        prefix = f"mcp__{server.name}__"

        def on_event(event: dict[str, Any]) -> None:
            for words in view.live(event, prefix):
                with suppress(OSError):  # a closed page is noticed below
                    emit({"type": "step", "words": words})

        asking = run_question(
            question,
            server,
            checked=True,
            session=session,
            spent=spent(thread),
            on_event=on_event,
            note=NOTE,
        )
        task = asyncio.create_task(asking)

        def stop() -> None:
            try:
                loop.call_soon_threadsafe(task.cancel)
            except RuntimeError:
                pass  # it has just ended

        self._stop = stop
        if self.stopped:
            task.cancel()
        try:
            while not task.done():
                await asyncio.wait({task}, timeout=SIGN_OF_LIFE)
                if not task.done():  # an answer that is there is saved, also for a closed page
                    emit({"type": "alive"})
            return None if task.cancelled() else task.result(), _lines(log)
        finally:
            self._stop = None
            task.cancel()
            # Ends `claude`, which `run_question` waits for.
            await asyncio.wait({task})
            collect(self.logs)


class Page(ThreadingHTTPServer):
    def __init__(self, asker: Asker, port: int = 0) -> None:
        super().__init__(("127.0.0.1", port), Handler)
        self.asker = asker
        self.secret = secrets.token_urlsafe(32)
        self.host = f"127.0.0.1:{self.server_port}"

    @property
    def address(self) -> str:
        # A browser doesn't send what stands after the `#`.
        return f"http://{self.host}/#{self.secret}"

    def close(self) -> None:
        """Stop the question that runs, wait until `claude` has ended, then stop listening."""
        self.asker.stop()
        if self.asker.busy.acquire(timeout=10):
            self.asker.busy.release()
        self.server_close()


class Handler(BaseHTTPRequestHandler):
    server: Page
    timeout = 30  # for a connection that sends nothing

    def do_GET(self) -> None:
        if self.headers.get("Host") != self.server.host:
            self._say(403, "This address isn't this page's.")
        elif self.path not in FILES:
            self._say(404, "Not found.")
        else:
            name, kind = FILES[self.path]
            self._send(200, kind, (Path(__file__).parent / name).read_bytes())

    def do_POST(self) -> None:
        if refused := self._refused():
            self._say(*refused)
        elif self.path == "/stop":
            self.server.asker.stop()
            self._say(200, "")
        elif self.path not in ("/ask", "/threads", "/thread", "/delete"):
            self._say(404, "Not found.")
        elif (given := self._json()) is None:
            self._say(400, "Not a request of this page.")
        elif self.path == "/ask":
            self._ask(given)
        else:
            self._threads(given)

    def _json(self) -> dict[str, Any] | None:
        try:
            given = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        except ValueError:
            return None
        return given if isinstance(given, dict) else None

    def _threads(self, given: dict[str, Any]) -> None:
        asker = self.server.asker
        if self.path == "/threads":
            self._give({"threads": asker.threads.list(), "busy": asker.busy.locked()})
        elif (thread := asker.threads.get(given.get("thread"))) is None:
            self._say(404, GONE)
        elif self.path == "/thread":
            shown = asker.drawn(thread)
            turns = [t | {"shown": s} for t, s in zip(thread["turns"], shown, strict=True)]
            self._give({"turns": turns, "notice": "" if remembered(thread) else FORGOTTEN})
        elif not asker.busy.acquire(blocking=False):
            self._say(409, "A question is still running. Delete the conversation after it.")
        else:
            try:
                asker.threads.delete(thread)
            finally:
                asker.busy.release()
            self._say(200, "")

    def _refused(self) -> tuple[int, str] | None:
        given = self.headers.get("X-Secret", "").encode()
        own = f"http://{self.server.host}"
        if self.headers.get("Host") != self.server.host or self.headers.get("Origin") != own:
            return 403, "Only this server's own page can ask."
        if not hmac.compare_digest(given, self.server.secret.encode()):
            return 403, "Open the address that `make web` printed last: it holds a new key."
        if self.headers.get_content_type() != "application/json":
            return 415, "Only JSON."
        length = self.headers.get("Content-Length", "")
        if not length.isascii() or not length.isdigit():
            return 411, "The length is missing."
        if int(length) > MAX_BODY:
            return 413, "The question is too long."
        return None

    def _ask(self, given: dict[str, Any]) -> None:
        question = given.get("question")
        if not isinstance(question, str) or not (question := question.strip()):
            self._say(400, "Type a question first.")
            return
        asker = self.server.asker
        if not asker.busy.acquire(blocking=False):
            self._say(409, "Another question is still running, maybe in another tab.")
            return
        asker.stopped = False
        try:
            # Read while `busy` is held: another tab may just have added to it.
            name = given.get("thread")
            thread = asker.threads.new() if name is None else asker.threads.get(name)
            if thread is None:
                self._say(404, GONE)
                return
            if only_redraws(question) and view.to_redraw(thread["turns"]):
                self._start(200, "application/x-ndjson")
                asker.redraw(question, thread, self._line)
                return
            if not remembered(thread):
                self._say(409, FORGOTTEN)
                return
            try:
                claude.check_ready()
            except claude.ClaudeError as error:
                self._say(503, str(error))
                return
            self._start(200, "application/x-ndjson")
            asker.ask(question, thread, self._line)
        except OSError:
            pass  # the page was closed, and the question has ended with it
        finally:
            asker.busy.release()

    def _line(self, message: dict[str, Any]) -> None:
        self.wfile.write(json.dumps(message, ensure_ascii=False).encode() + b"\n")

    def _say(self, status: int, message: str) -> None:
        self._give({"message": message}, status)

    def _give(self, found: dict[str, Any], status: int = 200) -> None:
        self._send(status, "application/json", json.dumps(found, ensure_ascii=False).encode())

    def _send(self, status: int, kind: str, body: bytes) -> None:
        self._start(status, kind, len(body))
        self.wfile.write(body)

    def _start(self, status: int, kind: str, length: int | None = None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", f"{kind}; charset=utf-8")
        for name, value in HEADERS.items():
            self.send_header(name, value)
        if length is not None:
            self.send_header("Content-Length", str(length))
        self.end_headers()

    def log_message(self, *_: Any) -> None:
        pass  # the terminal shows the address, not each request


def _interrupt(*_: Any) -> None:
    raise KeyboardInterrupt


def main(deployment: Path, user: str) -> None:
    try:
        claude.check_ready()
        # As `make chat` does: it asks as `user`.
        server = claude.Server(**copilot.command(deployment, find(deployment), user=user))
    except (claude.ClaudeError, PlatformError) as error:
        sys.exit(str(error))
    if user and user not in users(deployment):
        print(f"{user!r} is not in {deployment / 'users.yaml'}, so it asks without a team.")
    collect_ended(LOGS)
    additive = set()
    with suppress(ContextError, duckdb.Error):  # the copilot's server says so when it is asked
        additive = {name for name, metric in certified_metrics().items() if metric["additive"]}
    logs = LOGS / str(os.getpid())
    page = Page(Asker(server, logs, Threads(THREADS, user), WORK, additive=additive))
    print(claude.USES_PLAN)
    print(f"Open {page.address}\nOnly this computer can. Ctrl-C ends it.", flush=True)
    for name in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(name, _interrupt)
    try:
        page.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        page.close()


if __name__ == "__main__":
    main(Path(sys.argv[1]), *sys.argv[2:])
