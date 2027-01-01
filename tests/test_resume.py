"""How the real Claude Code goes on with a conversation, which the web page's follow-ups rest on
(ADR-0045). A stand-in for the API answers, on this machine, with a made-up key and an empty home:
no model and no sign-in. Skipped where `claude` isn't installed, as in CI.
"""

import json
import os
import re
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


def run(url, home, work, prompt, session, system="Today."):
    server = claude.Server(
        command=sys.executable, args=[str(Path(__file__).with_name("mini_server.py"))]
    )
    # Only these: nothing of this machine's setup, and no address but the stand-in's.
    env = {"PATH": os.environ["PATH"], "HOME": str(home)} | claude.SETTINGS
    env |= {"ANTHROPIC_BASE_URL": url, "ANTHROPIC_API_KEY": "made-up"}
    env |= {"CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1"}
    command = [claude.COMMAND, "-p", "--output-format", "stream-json", "--verbose"]
    command += ["--model", "claude-sonnet-5-6", "--system-prompt", system, *claude.limits(server)]
    hooks = json.dumps(check.settings(home.parent / "notes", server.name))
    command += ["--settings", hooks, *session.options]
    done = subprocess.run(  # noqa: PLW1510 - the result event says what failed
        command, cwd=work, env=env, input=prompt, capture_output=True, text=True, timeout=60
    )
    events = [json.loads(line) for line in done.stdout.splitlines() if line.startswith("{")]
    return next(event for event in events if event["type"] == "result")


def project(repo, home):
    """A repo with rules and notes for Claude Code, as the page's folder is inside of one."""
    work = repo / "data" / "web-work"
    work.mkdir(parents=True)
    subprocess.run(["git", "init", "-q", "-b", "PROJECT-BRANCH", repo], check=True)
    for name in ("CLAUDE.md", "AGENTS.md", "CLAUDE.local.md"):
        (repo / name).write_text("PROJECT-RULES")
    for folder in (repo, work):
        name = re.sub(r"[^A-Za-z0-9]", "-", str(folder.resolve()))
        memory = home / ".claude" / "projects" / name / "memory"
        memory.mkdir(parents=True)
        (memory / "MEMORY.md").write_text("PROJECT-MEMORY")
    return work


@pytest.mark.skipif(shutil.which(claude.COMMAND) is None, reason="needs Claude Code")
def test_a_follow_up_goes_on_with_the_conversation_and_is_checked(tmp_path, monkeypatch):
    home, repo = tmp_path / "home", tmp_path / "repo"
    work = project(repo, home)
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(home / ".claude"))
    query = {"type": "tool_use", "id": "toolu_1", "name": "mcp__data__run_sql", "input": {}}
    replies = [[query], [text("3.")], [text(f"3. {LINE}")]]
    replies += [[text("A failed one.")], [text("Twice that is 6.")], [text("Half is 3.")]]
    one = claude.Session(str(uuid.uuid4()), work)
    dropped = claude.Session(str(uuid.uuid4()), work, resume=one.id)
    two = claude.Session(str(uuid.uuid4()), work, resume=one.id)
    three = claude.Session(str(uuid.uuid4()), work, resume=two.id)
    with fake_api(replies) as (url, asked):
        first = run(url, home, work, "How many?", one)
        run(url, home, work, "To be dropped", dropped)
        second = run(url, home, work, "And twice that?", two)
        # As on the page: an older copy is deleted once there is a newer one.
        for session in (one, dropped):
            assert remembered({"session": session.id})
            forget(session.id)
        third = run(url, home, work, "And half of that?", three, system="Tomorrow.")
    results = (first, second, third)
    assert [r["result"] for r in results] == [
        f"3. {LINE}",  # the check sent "3." back
        "Twice that is 6.",
        "Half is 3.",
    ]
    assert [r["session_id"] for r in results] == [one.id, two.id, three.id]
    sent = json.dumps(asked[-1]["messages"])
    assert all(q in sent for q in ("How many?", "And twice that?", "And half of that?"))
    # It keeps its first system prompt, so what the page has to say goes with each question.
    assert "Today." in str(asked[-1]["system"]) and "Tomorrow." not in str(asked[-1])
    # A copy leaves the one it goes on from as it was.
    assert "To be dropped" not in sent
    # Nothing of the repo, its branch, or the user's notes on it reaches Claude.
    assert "PROJECT-" not in json.dumps(asked) and str(repo) not in json.dumps(asked)
    verdicts = sorted(f.read_text().count('"verdict"') for f in (tmp_path / "notes").iterdir())
    assert verdicts == [1, 1, 1, 2]  # it read each question's answers, each with its own notes
    # Tokens and cost are of the whole conversation.
    used = [next(iter(r["modelUsage"].values()))["inputTokens"] for r in results]
    assert used == [300, 400, 500]
    assert first["total_cost_usd"] < second["total_cost_usd"] < third["total_cost_usd"]
    # Each is one file, where the page looks for it, and nothing else holds its words.
    for session in (two, three):
        forget(session.id)
    assert not [
        f for f in home.rglob("*") if f.is_file() and "How many" in f.read_text("utf-8", "ignore")
    ]
