"""The check in code of an answer's label and source (ADR-0039), without Claude."""

import json
import subprocess
import sys
from pathlib import Path

import pytest
from agents import check

EVENTS, DAILY = "core_metrics.revenue_events", "core_metrics.daily_revenue"


def certified(*metrics, tables=(DAILY,)):
    return {"certified": True, "metrics": list(metrics), "tables": list(tables)}


def sql(*tables):
    return {"certified": False, "label": "uncertified", "tables": list(tables)}


def line(tables):
    return f"Any figure or list here read with SQL from {tables} is uncertified."


def result(source, session="s", prompt="p", tool="run_sql"):
    said = {"source": source, "rows": [[5]]} if source else {"metrics": []}
    return {
        "hook_event_name": "PostToolUse",
        "session_id": session,
        "prompt_id": prompt,
        "tool_name": f"mcp__data__{tool}",
        "tool_response": [{"type": "text", "text": json.dumps(said)}],
    }


def answer(text, session="s", prompt="p", tasks=()):
    return {
        "hook_event_name": "Stop",
        "session_id": session,
        "prompt_id": prompt,
        "last_assistant_message": text,
        "background_tasks": list(tasks),
    }


def verdicts(folder, name="s.p"):
    lines = (folder / f"{name}.jsonl").read_text().splitlines()
    return [note["verdict"] for note in map(json.loads, lines) if "verdict" in note]


@pytest.mark.parametrize(
    "said",
    [
        line(EVENTS),
        f"**{line(f'`{EVENTS}`')}**",
        line(EVENTS).upper(),
        f"It was 5.\n\n> {line(EVENTS)}\n\nMore?",
        line(EVENTS).replace(" is ", "\nis "),
    ],
)
def test_the_line_may_be_formatted(said):
    assert check.missing(said, [sql(EVENTS)]) == ""


@pytest.mark.parametrize(
    "said",
    [
        "",
        "5 EUR.",
        "5 EUR, uncertified, from core_metrics.revenue_events.",
        line(DAILY),  # the wrong table
        line(f"{EVENTS} and {DAILY}"),  # one that wasn't used
        line(EVENTS).replace("is uncertified", "is certified"),
    ],
)
def test_without_the_right_line_the_answer_goes_back(said):
    reason = check.missing(said, [sql(EVENTS)])
    assert line(EVENTS) in reason


@pytest.mark.parametrize("both", [f"{EVENTS} and {DAILY}", f"{DAILY}, {EVENTS}"])
def test_every_table_is_named(both):
    sources = [sql(EVENTS), sql(DAILY)]
    assert check.missing(line(both), sources) == ""
    assert check.missing(line(EVENTS) + line(DAILY), sources) == ""
    assert line(f"{DAILY} and {EVENTS}") in check.missing(line(EVENTS), sources)


def test_three_tables_can_be_listed():
    tables = [EVENTS, DAILY, "a.b"]
    assert check.missing(line(f"{EVENTS}, {DAILY}, and a.b"), [sql(*tables)]) == ""


@pytest.mark.parametrize(
    "said", ["Net revenue was 5.", "`net_revenue`: 5", "From core_metrics.daily_revenue: 5"]
)
def test_a_certified_answer_names_a_metric_or_a_table(said):
    assert check.missing(said, [certified("net_revenue")]) == ""


@pytest.mark.parametrize("said", ["", "It was 5.", "Subnet revenues were 5."])
def test_a_certified_answer_without_a_source_goes_back(said):
    assert "net_revenue" in check.missing(said, [certified("net_revenue")])


def test_with_both_kinds_the_line_is_needed_and_enough():
    sources = [certified("net_revenue"), sql(EVENTS)]
    assert line(EVENTS) in check.missing("Net revenue was 5.", sources)
    assert check.missing(line(EVENTS), sources) == ""


def test_an_answer_without_a_result_is_not_checked(tmp_path):
    assert check.handle(answer("No metric covers that."), tmp_path) == {}
    assert verdicts(tmp_path) == ["ok"]


def test_an_answer_goes_back_whole_and_passes_once_mended(tmp_path):
    assert check.handle(result(sql(EVENTS)), tmp_path) == {}
    said = check.handle(answer("5 EUR."), tmp_path)
    assert said["decision"] == "block"
    assert line(EVENTS) in said["reason"] and "whole answer again" in said["reason"]
    assert check.handle(answer(f"5 EUR. {line(EVENTS)}"), tmp_path) == {}
    assert verdicts(tmp_path) == ["sent back", "ok"]


def test_it_gives_up_after_three_times_and_says_so(tmp_path):
    check.handle(result(sql(EVENTS)), tmp_path)
    said = [check.handle(answer("5 EUR."), tmp_path) for _ in range(4)]
    assert [s.get("decision") for s in said] == ["block"] * 3 + [None]
    assert "did not pass the check" in said[3]["systemMessage"]
    assert verdicts(tmp_path) == ["sent back"] * 3 + ["gave up"]


def test_sessions_and_questions_do_not_mix(tmp_path):
    check.handle(result(sql(EVENTS)), tmp_path)
    assert check.handle(answer("5 EUR.", session="other"), tmp_path) == {}
    assert check.handle(answer("5 EUR.", prompt="next"), tmp_path) == {}
    assert check.handle(answer("5 EUR."), tmp_path)["decision"] == "block"


def test_an_answer_waits_for_an_agent_that_still_runs(tmp_path):
    check.handle(result(sql(EVENTS)), tmp_path)
    assert check.handle(answer("Looking.", tasks=[{"id": "a"}]), tmp_path) == {}
    assert verdicts(tmp_path) == ["waiting"]


@pytest.mark.parametrize("response", ["<persisted-output>", [], {}, None, [{"type": "image"}]])
def test_a_result_that_cannot_be_read_is_said_and_never_passes(tmp_path, response):
    check.handle(result(sql(EVENTS)) | {"tool_response": response}, tmp_path)
    said = check.handle(answer(line(EVENTS)), tmp_path)
    assert "couldn't be read" in said["systemMessage"]
    assert verdicts(tmp_path) == ["failed"]


def run(folder, given, script=check.__file__):
    command = [sys.executable, "-I", script, str(folder)]
    return subprocess.run(command, input=given, capture_output=True, text=True, check=True).stdout


def test_as_a_script_it_reads_and_answers_in_json(tmp_path):
    assert run(tmp_path, json.dumps(result(sql(EVENTS)))) == ""
    assert json.loads(run(tmp_path, json.dumps(answer("5 EUR."))))["decision"] == "block"


@pytest.mark.parametrize("given", ["", "{}", '{"hook_event_name": "Stop"}'])
def test_a_crash_is_a_warning_and_not_silence(tmp_path, given):
    assert "did not pass the check" in json.loads(run(tmp_path, given))["systemMessage"]


def test_a_hang_is_a_warning_and_not_silence(tmp_path):
    script = tmp_path / "check.py"
    slow = "def handle(*_):\n    import time\n    time.sleep(30)\n\n\nif __name__"
    text = Path(check.__file__).read_text().replace("SECONDS = 10", "SECONDS = 1")
    script.write_text(text.replace("if __name__", slow))
    said = json.loads(run(tmp_path, json.dumps(answer("5 EUR.")), str(script)))
    assert "TimeoutError" in said["systemMessage"]


def test_the_hooks_see_only_the_results_with_numbers():
    hooks = check.settings(Path("/notes"), "data")["hooks"]
    [after], [stop] = hooks["PostToolUse"], hooks["Stop"]
    assert (
        after["matcher"]
        == "mcp__data__(run_metric_query|get_experiment_results|compare_periods|run_sql)"
    )
    assert after["hooks"] == stop["hooks"]
    assert stop["hooks"][0]["timeout"] > check.SECONDS
