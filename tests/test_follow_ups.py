"""`make follow-ups` (ADR-0046), on hand-written conversations."""

import datetime as dt
import json

import pytest
from copilot import gaps
from web.follow_ups import follow_ups, main

GAP = gaps.Gap("sales", "events", "a", dt.date(2026, 9, 5), dt.date(2026, 9, 7))
[WARNING] = [w["message"] for w in gaps.warnings([GAP], [])]
START = dt.datetime(2027, 1, 1, 12, tzinfo=dt.UTC)


def turn(minute, question, *warnings, sql=None):
    time = (START + dt.timedelta(minutes=minute)).isoformat(timespec="seconds")
    steps = [{"words": "Looks up"}, *([{"sql": sql}] if sql else [])]
    return {
        "time": time,
        "question": question,
        "shown": {"warnings": list(warnings), "steps": steps},
    }


def save(folder, name, *turns):
    (folder / f"{name}.json").write_text(json.dumps({"turns": turns}), encoding="utf-8")


def test_only_questions_after_a_warning_of_missing_rows_are_follow_ups(tmp_path, capsys):
    save(
        tmp_path,
        "one",
        turn(1, "Sales in September?", WARNING),
        turn(5, "Only for a?", sql="SELECT 1"),
        turn(6, "As a pie") | {"shown": {"type": "redrawn"}},  # no question for Claude
        turn(7, "Since when?", WARNING),
    )
    save(tmp_path, "two", turn(2, "Sales in May?", "The data is old."), turn(3, "And June?"))
    save(tmp_path, "three", turn(3, "Revenue?", WARNING), turn(6, "Stopped"))
    (tmp_path / "broken.json").write_text("{", encoding="utf-8")
    save(tmp_path, "empty", turn(1, "Sales?") | {"shown": None})
    found = follow_ups(tmp_path, START)
    assert [(f.question, f.first, f.sql) for f in found] == [
        ("Only for a?", "Sales in September?", ["SELECT 1"]),
        ("Stopped", "Revenue?", []),
        ("Since when?", "Sales in September?", []),
    ]
    said = capsys.readouterr().err
    assert "broken.json" in said and "empty.json" in said


def test_what_was_dealt_with_is_not_listed_again(tmp_path, capsys):
    """The one at the minute itself was read, the one after it wasn't."""
    save(tmp_path, "one", turn(1, "Sales?", WARNING), turn(5, "Old one?"), turn(6, "New one?"))
    (tmp_path / "source.yaml").write_text("follow_ups_read_to: 2027-01-01T12:05:00+00:00\n")
    main(tmp_path, tmp_path)
    said = capsys.readouterr().out
    assert said.startswith("1 follow-up(s)") and "New one?" in said and "Old one?" not in said


def test_a_folder_that_is_not_there_is_said(tmp_path):
    (tmp_path / "source.yaml").write_text("follow_ups_read_to: 2027-01-01\n")
    with pytest.raises(SystemExit, match="doesn't exist"):
        main(tmp_path, tmp_path / "none")


@pytest.mark.parametrize("read_to", ["2027-01-01", "2027-01-01T12:05:00", "2027-01-01 12:05:00"])
def test_a_time_without_a_zone_is_utc(tmp_path, capsys, read_to):
    later = turn(6, "New one?") | {"time": "2027-01-01T12:06:00"}
    save(tmp_path, "one", turn(1, "Sales?", WARNING), later)
    (tmp_path / "source.yaml").write_text(f"follow_ups_read_to: {read_to}\n")
    main(tmp_path, tmp_path)
    assert "New one?" in capsys.readouterr().out
