"""Check in code that an answer says which figures are uncertified, or names its source (ADR-0039).

A hook for Claude Code, without a model. After each query it notes where the numbers came from
(`PostToolUse`). When Claude has answered, it reads the answer (`Stop`) and sends it back with the
reason if the label or the source is missing. Claude isn't told beforehand, so its first answer is
what it would have said without the check.

It only sees what Claude Code gives it: it doesn't check a figure, a date or a warning.

    python check.py <folder for the notes>      the hook's input comes on stdin

One file per question, `<session>.<prompt>.jsonl`: a line per query, and a verdict per answer.
"""

import json
import re
import signal
import sys
from pathlib import Path
from typing import Any

# The tools whose results hold numbers. Each result says in `source` where they came from.
TOOLS = ("run_metric_query", "get_experiment_results", "compare_periods", "run_sql")
SECONDS = 10  # for one look at an answer. Claude Code lets it through when a hook hangs.
MAX_SENT_BACK = 3  # per question. A judgement: each time costs another answer.

OK = "ok"
SENT_BACK = "sent back"
WAITING = "waiting"  # an agent is still at work, so the answer isn't the last one
GAVE_UP = "gave up"  # still wrong after MAX_SENT_BACK times
FAILED = "failed"  # the check itself didn't work

LINE = "Any figure or list here read with SQL from {} is uncertified."
SAID = re.compile(re.escape(LINE).replace(re.escape("{}"), "(.{1,500}?)"), re.IGNORECASE)
AGAIN = "Give the whole answer again, not only the part that changes. Change nothing else in it."


def settings(folder: Path, server: str) -> dict[str, Any]:
    """The hooks for Claude Code's settings. `server` is the copilot's name there."""
    hook = {
        "type": "command",
        "command": sys.executable,
        "args": ["-I", str(Path(__file__).resolve()), str(folder)],
        "timeout": SECONDS * 2,
    }
    tools = f"mcp__{re.escape(server)}__({'|'.join(TOOLS)})"
    return {
        "hooks": {
            "PostToolUse": [{"matcher": tools, "hooks": [hook]}],
            "Stop": [{"hooks": [hook]}],
        }
    }


def _plain(text: str) -> str:
    """Without what Markdown adds, and with one space between words."""
    return " ".join(re.sub(r"[*`\\]", "", text).split())


def _names(answer: str, name: str) -> bool:
    """Whether the answer has this name, also written as words: `net_revenue` as "Net revenue"."""
    words = re.escape(name.lower().replace("_", " "))
    return re.search(rf"(?<!\w){words}(?!\w)", answer.lower().replace("_", " ")) is not None


def missing(answer: str, sources: list[dict[str, Any]]) -> str:
    """What the answer has to add, given the `source` of each result behind it. "" if nothing."""
    answer = _plain(answer)
    uncertified = [s for s in sources if not s["certified"]]
    if uncertified:
        tables = {table for source in uncertified for table in source["tables"]}
        said = {
            name.lower()
            for match in SAID.finditer(answer)
            for name in re.split(r",\s*(?:and\s+)?|\s+and\s+", match[1])
        }
        if said == {table.lower() for table in tables}:
            return ""
        line = LINE.format(" and ".join(sorted(tables)))
        return f'SQL was used for this question, so the answer needs this line, word for word: "{line}"'
    metrics = sorted({metric for source in sources for metric in source["metrics"]})
    tables = sorted({table for source in sources for table in source["tables"]})
    # A table also counts without its schema.
    if not sources or any(
        _names(answer, name) for name in [*metrics, *tables, *(t.split(".")[-1] for t in tables)]
    ):
        return ""
    return f"The answer doesn't say where its numbers come from. Name the metric: {', '.join(metrics)}."


def _source(response: Any) -> dict[str, Any]:
    """The `source` of a tool's result, which is JSON in text blocks."""
    if isinstance(response, dict):
        response = response["content"]
    if not isinstance(response, str):
        response = "".join(block["text"] for block in response if block["type"] == "text")
    source = json.loads(response)["source"]
    return {
        "certified": source["certified"] is True,
        "metrics": list(source.get("metrics", [])),
        "tables": list(source["tables"]),
    }


def _verdict(event: dict[str, Any], notes: list[dict[str, Any]]) -> tuple[str, str]:
    if event.get("background_tasks"):
        return WAITING, ""
    if unread := [note["unread"] for note in notes if "unread" in note]:
        return FAILED, f"a result couldn't be read: {unread[0]}"
    reason = missing(
        event["last_assistant_message"] or "", [n["source"] for n in notes if "source" in n]
    )
    if not reason:
        return OK, ""
    if sum(note.get("verdict") == SENT_BACK for note in notes) >= MAX_SENT_BACK:
        return GAVE_UP, reason
    return SENT_BACK, reason


def _file(folder: Path, session: str, prompt: str) -> Path:
    return folder / f"{Path(session).name}.{Path(prompt).name}.jsonl"


def sent_back(folder: Path, session: str, prompt: str) -> int:
    """How often answers to this question were sent back."""
    file = _file(folder, session, prompt)
    lines = file.read_text(encoding="utf-8").splitlines() if file.exists() else []
    return sum(json.loads(line).get("verdict") == SENT_BACK for line in lines)


def handle(event: dict[str, Any], folder: Path) -> dict[str, Any]:
    """Note a result, or judge an answer. What Claude Code is told, if anything."""
    file = _file(folder, event["session_id"], event["prompt_id"])
    if event["hook_event_name"] == "PostToolUse":
        try:
            note = {"source": _source(event["tool_response"])}
        except (KeyError, TypeError, ValueError) as error:
            note = {"unread": f"{event.get('tool_name')}: {type(error).__name__}: {error}"}
        verdict = reason = ""
    else:
        lines = file.read_text(encoding="utf-8").splitlines() if file.exists() else []
        verdict, reason = _verdict(event, [json.loads(line) for line in lines])
        note = {"verdict": verdict, "reason": reason}
    folder.mkdir(parents=True, exist_ok=True)
    with file.open("a", encoding="utf-8") as out:
        out.write(json.dumps(note) + "\n")
    if verdict == SENT_BACK:
        return {"decision": "block", "reason": f"{reason} {AGAIN}"}
    if verdict in (GAVE_UP, FAILED):
        return _warning(reason)
    return {}


def _warning(why: str) -> dict[str, Any]:
    """For the user. The answer isn't held back: Claude can't mend what is wrong with the check."""
    return {"systemMessage": f"This answer did not pass the check of its label and source: {why}"}


def _too_long(*_: Any) -> None:
    raise TimeoutError(f"no verdict after {SECONDS} seconds")


def main(folder: str) -> None:
    # Claude Code lets an answer through when its hook crashes or hangs, whatever `onFailure` says,
    # so both end here, in a warning.
    signal.signal(signal.SIGALRM, _too_long)
    signal.alarm(SECONDS)
    try:
        said = handle(json.load(sys.stdin), Path(folder))
    except Exception as error:  # noqa: BLE001
        said = _warning(f"{type(error).__name__}: {error}")
    if said:
        print(json.dumps(said))


if __name__ == "__main__":
    main(sys.argv[1])
