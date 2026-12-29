"""Fixtures of both test folders, `tests/` and each deployment's."""

import json
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parent / "tests" / "fake_claude.py"


class FakeClaude:
    def __init__(self, folder):
        self.folder = folder

    def replies(self, *calls):
        (self.folder / "replies.json").write_text(json.dumps(calls))

    def behaviour(self, source):
        (self.folder / "behaviour.py").write_text(source)

    def status(self, **status):
        (self.folder / "status.json").write_text(json.dumps(status))

    @property
    def calls(self):
        log = self.folder / "calls.jsonl"
        return [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []


@pytest.fixture
def fake_claude(tmp_path, monkeypatch):
    """A `claude` on the PATH that the test scripts. No test calls the real one."""
    folder = tmp_path / "fake-claude"
    folder.mkdir()
    command = folder / "claude"
    command.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{SCRIPT}" "$@"\n')
    command.chmod(0o755)
    monkeypatch.setenv("PATH", str(folder), prepend=":")
    monkeypatch.setenv("FAKE_CLAUDE", str(folder))
    monkeypatch.delenv("CLAUDE_CONFIG_DIR", raising=False)
    return FakeClaude(folder)


@pytest.fixture(autouse=True, scope="session")
def _own_query_log(tmp_path_factory):
    """No test, and no server a test starts, writes into the real query log."""
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("COPILOT_QUERY_LOG", str(tmp_path_factory.mktemp("log") / "queries.jsonl"))
        yield
