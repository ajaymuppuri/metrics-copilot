"""`make follow-ups`: what was asked on the web page after an answer warned of missing rows
(ADR-0046). Each question that comes up again and again can become a check in the deployment's
source.yaml (`look_into`), so that nobody has to ask it.

    python -m web.follow_ups <deployment folder> [folder with the saved conversations]

It only reads and prints, without Claude. Questions up to `follow_ups_read_to` in source.yaml were
dealt with before.
"""

import datetime as dt
import json
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any, NamedTuple

import yaml
from copilot.gaps import PROBABLY

from web.server import THREADS
from web.view import REDRAWN


class FollowUp(NamedTuple):
    time: dt.datetime
    question: str
    first: str  # the question that the conversation began with
    sql: list[str]  # what answered it


def _time(value: Any) -> dt.datetime:
    """A time, or a day's start. In UTC if it has no zone. Raises ValueError."""
    time = value if isinstance(value, dt.datetime) else dt.datetime.fromisoformat(str(value))
    return time if time.tzinfo else time.replace(tzinfo=dt.UTC)


def _conversations(folder: Path) -> Iterator[list[dict[str, Any]]]:
    for file in sorted(folder.glob("*.json")):
        try:
            turns = json.loads(file.read_text(encoding="utf-8"))["turns"]
            _ = [(_time(t["time"]), t["question"], t["shown"].keys()) for t in turns]
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
            print(f"Left out {file.name}, which can't be read: {error}", file=sys.stderr)
            continue
        yield turns


def follow_ups(folder: Path, after: dt.datetime) -> list[FollowUp]:
    """The questions in `folder` asked later than `after`, the oldest first."""
    found = []
    for turns in _conversations(folder):
        warned = False
        for turn in turns:
            time, shown = _time(turn["time"]), turn["shown"]
            if warned and time > after and shown.get("type") != REDRAWN:
                sql = [step["sql"] for step in shown.get("steps", []) if step.get("sql")]
                found.append(FollowUp(time, turn["question"], turns[0]["question"], sql))
            warned = warned or any(PROBABLY in text for text in shown.get("warnings", []))
    return sorted(found)


def main(deployment: Path, folder: Path) -> None:
    source = yaml.safe_load((deployment / "source.yaml").read_text(encoding="utf-8"))
    after = _time(source["follow_ups_read_to"])
    if not folder.is_dir():
        sys.exit(f"No saved conversations: {folder} doesn't exist. THREADS=<folder> names another.")
    found = follow_ups(folder, after)
    print(f"{len(found)} follow-up(s) about missing rows after {after.isoformat()} in {folder}")
    for one in found:
        print(f"\n{one.time.isoformat()}  {one.question}\n  began with: {one.first}")
        for sql in one.sql:
            print("  " + sql.replace("\n", "\n  "))


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]) if sys.argv[2:] and sys.argv[2] else THREADS)
