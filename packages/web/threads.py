"""The saved conversations of the web page (ADR-0045): one file for each, on this computer only.

A file holds what the page showed, so it can be read again without Claude. To go on with one,
Claude Code also needs its own copy, which it keeps in its folder in the user's home and deletes
by itself after a while (30 days, unless that is set otherwise).
"""

import datetime as dt
import json
import os
import re
import shutil
import uuid
from pathlib import Path
from typing import Any

ID = re.compile(r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}")


class Threads:
    """The threads of one user. Another user's aren't shown: their words can mean other metrics."""

    def __init__(self, folder: Path, user: str = "") -> None:
        self.folder, self.user = folder, user

    def new(self) -> dict[str, Any]:
        """`session` is Claude Code's copy, None until there is an answer. `spent` is what Claude
        Code has counted for it so far.
        """
        made = {"id": str(uuid.uuid4()), "user": self.user, "turns": []}
        return made | {"session": None, "spent": None}

    def get(self, name: Any) -> dict[str, Any] | None:
        if not isinstance(name, str) or not ID.fullmatch(name):
            return None  # it becomes a file's name
        return self._read(self.folder / f"{name}.json")

    def _read(self, file: Path) -> dict[str, Any] | None:
        try:
            thread = json.loads(file.read_text(encoding="utf-8"))
            own = thread["user"] == self.user and thread["id"] == file.stem
            whole = all({"time", "question", "shown"} <= turn.keys() for turn in thread["turns"])
            return thread if own and whole and ID.fullmatch(file.stem) and thread["turns"] else None
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            return None

    def list(self) -> list[dict[str, Any]]:
        """The last used first."""
        found = filter(None, map(self._read, self.folder.glob("*.json")))
        short = (
            {"id": t["id"], "title": t["turns"][0]["question"], "time": t["turns"][-1]["time"]}
            for t in found
        )
        return sorted(short, key=lambda thread: thread["time"], reverse=True)

    def add(self, thread: dict[str, Any], question: str, asked: dt.datetime, shown: dict) -> None:
        turn = {"time": asked.isoformat(timespec="seconds"), "question": question, "shown": shown}
        file = self.folder / f"{thread['id']}.json"
        # Another `make web` may have added to it since it was read.
        thread["turns"] = [*(self._read(file) or thread)["turns"], turn]
        self.folder.mkdir(parents=True, exist_ok=True)
        whole = file.with_suffix(".new")  # so that a crash can't cut off the saved one
        whole.touch(mode=0o600)  # for its user only
        whole.write_text(json.dumps(thread, ensure_ascii=False), encoding="utf-8")
        whole.replace(file)

    def delete(self, thread: dict[str, Any]) -> None:
        forget(thread["session"])
        (self.folder / f"{thread['id']}.json").unlink(missing_ok=True)


def _kept(session: Any) -> list[Path]:
    """Claude Code's files of a conversation: `<id>.jsonl`, and a folder `<id>` of long results.

    They get deleted, and the user's other conversations are beside them. So only a whole id counts.
    """
    if not isinstance(session, str) or not ID.fullmatch(session):
        return []
    home = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
    return [*home.glob(f"projects/*/{session}.jsonl"), *home.glob(f"projects/*/{session}")]


def remembered(thread: dict[str, Any]) -> bool:
    """Whether Claude Code can still go on with it."""
    return thread["session"] is None or bool(_kept(thread["session"]))


def forget(session: str | None) -> None:
    for path in _kept(session):
        shutil.rmtree(path) if path.is_dir() else path.unlink(missing_ok=True)
