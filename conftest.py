"""Fixtures of both test folders, `tests/` and each deployment's."""

import json
import os
import sys
from pathlib import Path

import pytest

# The seconds a test may take, with its setup, by folder (ADR-0047). In `tests/` nothing needs a lake.
LIMITS = {"tests": 10, "deployments": 45}
_SECONDS = pytest.StashKey[float]()

SCRIPT = Path(__file__).parent / "tests" / "fake_claude.py"


def _own_limit(seconds, why):
    """The arguments of `@pytest.mark.slow`: both are needed."""
    if not isinstance(seconds, int | float):
        raise TypeError("`seconds` is a number")
    if not why.strip():
        raise ValueError("say why")
    return seconds


def time_limit(item):
    if marker := item.get_closest_marker("slow"):
        return _own_limit(*marker.args, **marker.kwargs)
    return LIMITS.get(item.path.relative_to(item.config.rootpath).parts[0], max(LIMITS.values()))


def pytest_runtest_setup(item):
    time_limit(item)  # a wrong marker is an error of its test


@pytest.hookimpl(wrapper=True)
def pytest_runtest_makereport(item, call):
    """In CI, fails a test that passed but took too long. Elsewhere the run only names it at its end:
    a computer that does other things too can be slow. What the first test of a file sets up for the
    others counts as its own time.
    """
    report = yield
    seconds = item.stash[_SECONDS] = item.stash.get(_SECONDS, 0) + call.duration
    if report.when == "call" and report.passed and seconds > (limit := time_limit(item)):
        message = (
            f"{item.nodeid} passed but took {seconds:.1f} s, and may take {limit:g}. Make it "
            'faster: see "Keeping the tests fast" in AGENTS.md.'
        )
        if os.environ.get("CI"):
            report.outcome, report.longrepr = "failed", message
        else:
            report.user_properties.append(("too slow", message))
    return report


def pytest_terminal_summary(terminalreporter):
    for report in terminalreporter.stats.get("passed", []):
        for name, message in report.user_properties:
            if name == "too slow":
                terminalreporter.write_line(f"TOO SLOW, fails in CI: {message}", yellow=True)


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
