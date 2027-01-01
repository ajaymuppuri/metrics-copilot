"""How the real Claude Code goes on with a conversation, which the web page's follow-ups rest on
(ADR-0045). A stand-in for the API answers, on this machine, with a made-up key and an empty home:
no model and no sign-in. Skipped where `claude` isn't installed, as in CI.
"""

import json
import os
import shutil
import subprocess
import sys
import uuid
from pathlib import Path

import pytest
from agents import check
from fake_api import fake_api
from web.threads import forget, remembered

from evals import claude

LINE = check.LINE.format("core_metrics.revenue_events")


def text(words):
    return {"type": "text", "text": words}


def run(url, home, notes, prompt, *options):
    server = claude.Server(
        command=sys.executable, args=[str(Path(__file__).with_name("mini_server.py"))]
    )
    # Only these: nothing of this machine's setup, and no address but the stand-in's.
    env = {"PATH": os.environ["PATH"], "HOME": str(home)} | claude.SETTINGS
    env |= {"ANTHROPIC_BASE_URL": url, "ANTHROPIC_API_KEY": "made-up"}
    env |= {"CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1"}
    command = [claude.COMMAND, "-p", "--output-format", "stream-json", "--verbose"]
    command += ["--model", "claude-sonnet-5-6", "--system-prompt", "Today.", *claude.limits(server)]
    command += ["--settings", json.dumps(check.settings(notes, server.name)), *options]
    done = subprocess.run(  # noqa: PLW1510 - the result event says what failed
        command,
        cwd=home.parent / "work",
        env=env,
        input=prompt,
        capture_output=True,
        text=True,
        timeout=60,
    )
    events = [json.loads(line) for line in done.stdout.splitlines() if line.startswith("{")]
    return next(event for event in events if event["type"] == "result")


@pytest.mark.skipif(shutil.which(claude.COMMAND) is None, reason="needs Claude Code")
def test_a_follow_up_goes_on_with_the_conversation_and_is_checked(tmp_path, monkeypatch):
    home, notes, work = tmp_path / "home", tmp_path / "notes", tmp_path / "work"
    home.mkdir()
    work.mkdir()
    query = {"type": "tool_use", "id": "toolu_1", "name": "mcp__data__run_sql", "input": {}}
    replies = [[query], [text("3.")], [text(f"3. {LINE}")]]
    replies += [[text("A failed one.")], [text("Twice that is 6.")]]
    names = [str(uuid.uuid4()) for _ in range(3)]
    one, dropped, two = (
        claude.Session(name, work, resume).options
        for name, resume in zip(names, (None, names[0], names[0]), strict=True)
    )
    with fake_api(replies) as (url, asked):
        first = run(url, home, notes, "How many?", *one)
        run(url, home, notes, "To be dropped", *dropped)
        second = run(url, home, notes, "And twice that?", *two)
    assert first["result"] == f"3. {LINE}"  # the check sent "3." back
    assert second["result"] == "Twice that is 6."
    assert [first["session_id"], second["session_id"]] == [names[0], names[2]]
    sent = json.dumps(asked[-1]["messages"])
    assert "How many?" in sent and "And twice that?" in sent
    # A copy leaves the one it goes on from as it was.
    assert "To be dropped" not in sent
    verdicts = sorted(file.read_text().count('"verdict"') for file in notes.iterdir())
    assert verdicts == [1, 1, 2]  # it read each question's answers, each with its own notes
    # Tokens and cost are of the whole conversation.
    [before], [after] = (r["modelUsage"].values() for r in (first, second))
    assert (before["inputTokens"], after["inputTokens"]) == (300, 400)
    assert second["total_cost_usd"] > first["total_cost_usd"]
    # Each is one file, where the page looks for it, and nothing else holds its words.
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(home / ".claude"))
    for name in names:
        assert remembered({"session": name})
        forget(name)
    assert not [
        f for f in home.rglob("*") if f.is_file() and "How many" in f.read_text("utf-8", "ignore")
    ]
