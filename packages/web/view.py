"""What the web page shows of an answer, taken from the results and not from Claude's words
(ADR-0045). Only plain values: the page puts them in as text, never as HTML.
"""

import json
import re
from collections.abc import Collection, Sequence
from typing import Any

from agents import check
from copilot import verdicts
from evals.agent import CUT_OFF, SENT_BACK
from evals.claude import ON_CREDITS
from evals.transcript import Outcome, ToolCall, Transcript

from web.charts import charts, pies, wanted

HELD_BACK = (verdicts.FAILED, verdicts.UNREADABLE)
REDRAWN = "redrawn"  # the type of a turn that only asked for another chart
MORE_ROWS = "There are more rows than these."
MOVERS = 3  # parts of a breakdown with the biggest change, for each breakdown
BLOCKS = re.compile(r"(?P<fence>```)|(?P<head>#{1,6}) +|(?P<item>[-*+]|\d+[.)]) +|(?P<row>\|)")
INLINE = re.compile(r"`([^`]+)`|\*\*(.+?)\*\*")
FILTER = re.compile(r"\{\{\s*\w+\(\s*['\"]([^'\"]+)['\"][^)]*\)\s*\}\}")
# What can leave rows out of a query's result, or add some.
NOT_WHOLE = re.compile(
    r"\b(?:limit|offset|fetch|having|qualify|sample|tablesample|distinct|rollup|cube|grouping|"
    r"union|intersect|except)\b",
    re.IGNORECASE,
)
RULE = re.compile(r"\|?[\s:|-]*-[\s:|-]*")


def _words(name: Any) -> str:
    return str(name).removeprefix("metric_time__").replace("__", " ").replace("_", " ")


def _list(value: Any) -> str:
    return ", ".join(map(_words, value)) if isinstance(value, list) else _words(value)


def _only(where: Any) -> str:
    """A query's filters: a number of one part mustn't read as the whole's."""
    if not where:
        return ""
    filters = where if isinstance(where, list) else [where]
    said = (FILTER.sub(lambda match: _words(match[1]), str(one)) for one in filters)
    said = [f"({one})" if len(filters) > 1 else one for one in said]
    return f", only where {' and '.join(said)}"


def step(name: str, given: dict[str, Any]) -> str:
    """One step of Claude in words."""
    span = f", {given.get('start') or 'the start'} to {given.get('end') or 'today'}"
    span = span if given.get("start") or given.get("end") else ""
    span += _only(given.get("where"))
    if name == "run_metric_query":
        by = f" by {_list(given['group_by'])}" if given.get("group_by") else ""
        return f"Queries {_list(given.get('metrics', 'a metric'))}{by}{span}"
    if name == "compare_periods":
        return f"Compares {_words(given.get('metric', 'a metric'))} of two periods{span}"
    if name == "get_experiment_results":
        return f"Reads the results of the A/B test {_words(given.get('experiment', ''))}{span}"
    if name == "run_sql":
        return "Reads a table with SQL"
    if name == "get_context":
        return "Looks up what the words of the question mean"
    if name == "list_metrics":
        return "Looks through the certified metrics"
    if name == "describe_metric":
        return f"Reads the definition of {_words(given.get('metric') or given.get('name') or '')}"
    return f"Uses {_words(name)}"


def live(event: dict[str, Any], prefix: str) -> list[str]:
    """The steps that an event of Claude Code starts, in words."""
    if event.get("type") == "user" and event.get("isSynthetic"):
        content = event["message"]["content"]
        said = "".join(b.get("text", "") for b in content if isinstance(b, dict))
        if said.startswith(SENT_BACK):
            return ["The check sent the answer back: its label or source was missing"]
    if event.get("type") != "assistant":
        return []
    return [
        step(block["name"].removeprefix(prefix), block["input"])
        for block in event["message"]["content"]
        if block["type"] == "tool_use"
    ]


def _sources(source: dict[str, Any], up_to: dict[str, Any]) -> list[str]:
    """The metrics, then each table with the latest day of its data."""
    return source.get("metrics", []) + [
        f"{table} (data up to {day})"
        if (day := up_to.get(table))
        else f"{table} (how recent its data is isn't known)"
        for table in source.get("tables", [])
    ]


def _table(title: str, columns: list[str], rows: list[list[Any]]) -> dict[str, Any]:
    return {"title": title, "columns": columns, "rows": rows}


def _comparison(result: dict[str, Any]) -> list[dict[str, Any]]:
    names = [f"{p['start']} to {p['end']}" for p in result["periods"].values()]
    values = ("before", "after", "change")
    total = [_words(result["metric"]), *(result["total"][v] for v in values)]
    movers = [
        [_words(name), part["part"], *(part[v] for v in values)]
        for name, found in result["by"].items()
        for part in sorted(found["parts"], key=lambda p: -abs(p["change"] or 0))[:MOVERS]
        if part["change"]
    ]
    return [
        _table("Both periods", ["metric", *names, "change"], [total]),
        _table("What changed most", ["split by", "part", *names, "change"], movers),
    ]


def _experiment(result: dict[str, Any]) -> list[dict[str, Any]]:
    versions = ("variant", "visitors", "conversions", "conversion_rate")
    against = ("variant", "baseline", "absolute_lift", "interval_lower", "interval_upper")
    against += ("p_value", "reason")
    return [
        _table(title, list(map(_words, names)), [[row.get(n) for n in names] for row in rows])
        for title, rows, names in (
            ("Versions", result["variants"], versions),
            ("Differences", result.get("comparisons") or [], against),
        )
    ]


def _tables(result: dict[str, Any], given: dict[str, Any]) -> list[dict[str, Any]]:
    if "periods" in result:
        return _comparison(result)
    if "variants" in result:
        return _experiment(result)
    columns, rows = result.get("columns", []), result.get("rows", [])
    if columns and columns[0].startswith("metric_time") and not given.get("order_by"):
        rows = sorted(rows, key=lambda row: str(row[0]))  # they come in any order
    return [_table("", columns, rows)]


def _notes(result: dict[str, Any]) -> list[str]:
    """What else has to be known to read the tables."""
    notes = [MORE_ROWS] if result.get("truncated") else []
    if "variants" in result:
        if left_out := result.get("excluded_visitors"):
            notes.append(f"Left out, as they saw more than one version: {left_out} visitor(s).")
        if level := result.get("confidence_level"):
            notes.append(f"The interval is at {level:.0%} confidence.")
        if reason := result.get("reason"):
            notes.append(f"No comparison: {_words(reason)}.")
    return notes


def _ranked(given: dict[str, Any]) -> str | None:
    """The metric that a query gives the biggest or smallest of, if it does."""
    order = given.get("order_by")
    first = str(order[0]).removeprefix("-") if isinstance(order, list) and order else None
    return first if given.get("limit") and first in _asked(given) else None


def _payload(text: str) -> dict[str, Any]:
    """The JSON of a result. The platform puts words before that of an error."""
    try:
        payload = json.loads(text[text.index("{") :])
    except ValueError:
        return {}
    return payload if isinstance(payload, dict) else {}


def _too_long(call: ToolCall, line: dict[str, Any] | None) -> dict[str, Any]:
    """A result that Claude Code cut off. Claude got its start, so an answer can rest on it: what is
    known without the result is still said.
    """
    said = "This result was too long for Claude, which got its start at most. It isn't shown."
    if call.name not in check.TOOLS:
        return {"error": said}
    codes = ", ".join(map(_words, (line or {}).get("warnings") or []))
    warning = (
        f"{step(call.name, call.input)}: the result was too long, and its warnings are cut off"
    )
    return {
        "error": said,
        "certified": call.name != "run_sql",
        "sources": _asked(call.input),
        "warnings": [f"{warning}: {codes}." if codes else f"{warning}."],
    }


def _asked(given: dict[str, Any]) -> list[str]:
    names = given.get("metrics") or [given[k] for k in ("metric", "experiment") if k in given]
    return list(map(str, names if isinstance(names, list) else [names]))


def result(call: ToolCall, log: list[dict[str, Any]]) -> dict[str, Any]:
    """One step with its result. `log` is the question's own query log: a comparison's SQL is only
    there. A line that is used is taken out.
    """
    shown: dict[str, Any] = {"words": step(call.name, call.input), "seconds": call.seconds}
    line = next(
        (x for x in log if (x["tool"], x["arguments"]) == (call.name, call.input)),
        None,
    )
    if line:
        log.remove(line)
    if call.result.startswith(CUT_OFF):
        return shown | _too_long(call, line)
    payload = _payload(call.result)
    if call.is_error:
        error = payload.get("error")
        error = error if isinstance(error, dict) else {}
        said = error.get("message") or call.result
        return shown | {"error": said, "held_back": error.get("code") in HELD_BACK}
    if call.name not in check.TOOLS:
        return shown  # it looked something up: no numbers
    source = payload.get("source") or {}
    sql = payload.get("sql") or (line or {}).get("sql")
    return shown | {
        "certified": source.get("certified") is True,
        "sources": _sources(source, payload.get("data_up_to") or {}),
        "warnings": [w["message"] for w in payload.get("warnings", [])],
        "tables": _tables(payload, call.input),
        "notes": _notes(payload),
        "ranked": _ranked(call.input),
        "sql": sql,
        "no_sql": None if sql else "This result comes without its SQL.",
    }


def _problem(transcript: Transcript) -> str:
    """Why there is no answer, or what is wrong with it. "" if nothing."""
    error = transcript.error or ""
    if transcript.usage_limit:
        said = f"Your Claude plan's limit is reached: {error.split(': ', 1)[-1]}."
        if ON_CREDITS in error:
            said += " The question was stopped. What was sent by then may be billed to them."
        return said
    if transcript.outcome == Outcome.ERROR:
        found = re.search(r"the MCP server failed: (\{.*\})", error, re.DOTALL)
        try:
            error = json.loads(found[1])["error"]["message"] if found else error
        except (ValueError, KeyError, TypeError):
            pass
        return f"There is no answer. {error.removeprefix('ClaudeError: ')}"
    if transcript.outcome == Outcome.MAX_TURNS:
        return "There is no answer: Claude needed more steps than a question gets."
    if transcript.outcome == Outcome.MODEL_REFUSAL:
        return "Claude declined to answer this question."
    if transcript.stop_reason == "max_tokens":
        return "The answer was too long and is cut off."
    if transcript.check and transcript.check.failed:
        return (
            f"This answer did not pass the check of its label and source. {transcript.check.failed}"
        )
    return ""


def _earlier(label: str, earlier: Sequence[dict[str, Any]]) -> list[str]:
    """What an answer can rest on besides its own queries. `earlier` is what the page showed of the
    answers that Claude remembers.
    """
    notes = []
    labels = {one["label"] for one in earlier}
    if label == "none" and labels - {"none"}:
        notes.append(
            "No query gave a number for this answer: a figure in it comes from earlier in this "
            "conversation, with the source and the warnings it had there."
        )
    elif any(one["warnings"] for one in earlier):
        notes.append(
            "A figure in it can also come from earlier in this conversation, with the warnings it "
            "had there."
        )
    if label != "uncertified" and "uncertified" in labels:
        notes.append("It may use uncertified figures from earlier in this conversation.")
    return notes


def answer(
    transcript: Transcript, log: list[dict[str, Any]], earlier: Sequence[dict[str, Any]] = ()
) -> dict[str, Any]:
    """Everything the page shows once a question is done."""
    log = list(log)
    steps = [result(call, log) for call in transcript.tool_calls]
    numbers = [s for s in steps if "certified" in s]
    label = "certified" if numbers else "none"
    if any(not s["certified"] for s in numbers):
        label = "uncertified"
    warnings = [f"A number was held back. {s['error']}" for s in steps if s.get("held_back")]
    warnings += [w for s in numbers for w in s["warnings"]]
    done = transcript.outcome == Outcome.COMPLETED
    return {
        "type": "answer",
        "problem": _problem(transcript),
        "text": markdown(transcript.final_text) if done else [],
        "label": label,
        "earlier": _earlier(label, earlier) if done else [],
        "sources": list(dict.fromkeys(name for s in numbers for name in s["sources"])),
        "warnings": list(dict.fromkeys(warnings)),
        "steps": steps,
        "sent_back": transcript.check.sent_back if transcript.check else 0,
        "seconds": transcript.seconds,
        "tokens": sum(
            getattr(transcript.total_usage, n)
            for n in ("input", "output", "cache_read", "cache_write")
        ),
        "cost_usd": transcript.cost_usd,
    }


def _sums(sql: str, column: str) -> bool:
    """Whether a query plainly gives `column` as the sum or count of all rows of each part. Anything
    less plain isn't known to add up.
    """
    if len(re.findall(r"\bselect\b", sql, re.IGNORECASE)) != 1 or NOT_WHOLE.search(sql):
        return False
    plain = r"(?:sum\(\s*(?!distinct\b)[\w.\"]+\s*\)|count\(\s*(?!distinct\b)[\w.\"*]+\s*\))"
    end = rf"\s+(?:as\s+)?\"?{re.escape(column)}\"?\s*(?:,|\bfrom\b)"
    return bool(re.search(rf"(?:\bselect\b|,)\s*{plain}{end}", sql, re.IGNORECASE))


def with_charts(
    shown: dict[str, Any], additive: Collection[str] = (), kind: str | None = None
) -> dict[str, Any]:
    """An answer with the charts of its tables. They aren't saved with it: they follow from the rows,
    so an old answer gets them too. Of a result that was cut off, only the biggest or smallest that
    were asked for get bars.

    `additive` are the certified metrics whose values can be added up. `kind` is the kind of chart
    that the question asks for: where it doesn't fit, the step says so and has its usual chart.
    """
    steps = []
    for found in shown.get("steps", []):
        if "tables" in found:
            cut = MORE_ROWS in found["notes"]
            drawn, why = [], ""
            certified, sql = found["certified"], found.get("sql") or ""

            def adds(name: str, certified: bool = certified, sql: str = sql) -> bool:
                return name in additive if certified else _sums(sql, name)

            for table in found["tables"]:
                if kind == "pies":
                    fit, said = pies(table, _words, certified=certified, adds=adds, cut=cut)
                    why = why or said
                    if fit:
                        if not certified and re.search(r"\bwhere\b", sql, re.IGNORECASE):
                            why = f"{why} The SQL's WHERE leaves rows out of this whole.".strip()
                        done = {one.pop("column") for one in fit}
                        rest = {
                            "title": "",
                            "columns": _without(table["columns"], done),
                            "rows": [_without(row, done) for row in table["rows"]],
                        }
                        fit += charts(rest, _words, certified=certified, adds=adds)
                        drawn.append(table | {"charts": fit})
                        continue
                fit = charts(table, _words, certified=certified, kind=kind, adds=adds)
                if cut:
                    top = found.get("ranked")
                    fit = [c for c in fit if c["kind"] == "bars" and c["series"] == [_words(top)]]
                drawn.append(table | {"charts": fit})
            found = found | {"tables": drawn}
            if kind and not _has(found, kind):
                why = why or f"This result doesn't fit a chart with {kind}."
            if why:
                found["notes"] = [*found["notes"], why]
        steps.append(found)
    return shown | ({"steps": steps} if steps else {})


def _without(values: list[Any], places: Collection[int]) -> list[Any]:
    return [value for at, value in enumerate(values) if at not in places]


def _has(step: dict[str, Any], kind: str) -> bool:
    return any(c["kind"] == kind for table in step.get("tables", []) for c in table["charts"])


def to_redraw(turns: Sequence[dict[str, Any]]) -> dict[str, Any] | None:
    """The last of a conversation's turns with numbers."""
    return next(
        (
            turn
            for turn in reversed(turns)
            if any(t["rows"] for s in turn["shown"].get("steps", []) for t in s.get("tables", []))
        ),
        None,
    )


def drawn(turns: Sequence[dict[str, Any]], additive: Collection[str]) -> list[dict[str, Any]]:
    """What the page shows of each turn of a conversation, with its charts. One that only asked for
    another chart has the numbers of the turn before it that has some. So has one that asked Claude
    for a chart, if Claude answered without looking anything up.
    """
    found = []
    for at, turn in enumerate(turns):
        kind, shown = wanted(turn["question"]), turn["shown"]
        again = shown["type"] == REDRAWN
        bare = kind and shown["type"] == "answer" and not shown["steps"] and not shown["problem"]
        if (again or bare) and (earlier := to_redraw(turns[:at])):
            steps = with_charts(earlier["shown"], additive, kind)["steps"]
            steps = [step for step in steps if step.get("tables")]
            fit = [step for step in steps if _has(step, kind)] or steps[-1:]
            redrawn = {"question": earlier["question"], "steps": fit}
            found.append(shown | (redrawn if again else {"redrawn": redrawn}))
        else:
            found.append(with_charts(shown, additive, kind))
    return found


def _inline(text: str) -> list[Any]:
    """Text, with bold and code as [tag, children]."""
    found, at = [], 0
    for match in INLINE.finditer(text):
        found.append(text[at : match.start()])
        found.append(["code", [match[1]]] if match[1] else ["strong", _inline(match[2])])
        at = match.end()
    return [part for part in (*found, text[at:]) if part]


def _cells(line: str) -> list[str]:
    parts = re.split(r"(?<!\\)\|", line.strip().removeprefix("|").removesuffix("|"))
    return [part.strip().replace("\\|", "|") for part in parts]


def markdown(text: str) -> list[Any]:
    """The little Markdown that Claude's answers use, as [tag, children]. The rest stays text."""
    out: list[Any] = []
    lines = text.splitlines()
    at = 0
    while at < len(lines):
        line = lines[at].strip()
        at += 1
        kind = BLOCKS.match(line)
        if not line:
            out.append(None)  # ends a paragraph or a list
        elif kind and kind["fence"]:
            code = []
            while at < len(lines) and not lines[at].strip().startswith("```"):
                code.append(lines[at])
                at += 1
            at += 1
            out.append(["pre", ["\n".join(code)]])
        elif kind and kind["head"]:
            out.append(["h3", _inline(line[kind.end() :])])
        elif kind and kind["row"] and at < len(lines) and RULE.fullmatch(lines[at].strip()):
            rows = [["tr", [["th", _inline(cell)] for cell in _cells(line)]]]
            at += 1
            while at < len(lines) and lines[at].strip().startswith("|"):
                rows.append(["tr", [["td", _inline(cell)] for cell in _cells(lines[at])]])
                at += 1
            out.append(["table", rows])
        elif kind and kind["item"]:
            tag = "ol" if kind["item"][0].isdigit() else "ul"
            item = ["li", _inline(line[kind.end() :])]
            if out and out[-1] and out[-1][0] == tag:
                out[-1][1].append(item)
            else:
                out.append([tag, [item]])
        elif out and out[-1] and out[-1][0] == "p":
            out[-1][1] += [" ", *_inline(line)]
        elif out and out[-1] and out[-1][0] in ("ul", "ol"):
            out[-1][1][-1][1] += [" ", *_inline(line)]  # goes on on the next line
        else:
            out.append(["p", _inline(line)])
    return [node for node in out if node]
