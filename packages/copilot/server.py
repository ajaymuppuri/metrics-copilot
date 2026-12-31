"""The copilot's MCP server (stdio): the data platform's tools and `get_context` (ADR-0006).

It starts the platform's own MCP server with that checkout's Python. Nothing of the platform is
imported here. `get_context` is answered here, from the knowledge graph, with or without the
platform's server. The platform's tools are passed on with the copilot's rules added:

- the instructions are the copilot's own, and each tool's description gets a line;
- a query for a name that isn't a certified metric is refused here;
- a result with numbers gets `source`, the metrics and tables it comes from, and `data_up_to`, the
  latest day of each table (ADR-0030);
- it also gets `definitions`, what each of its metrics counts (ADR-0032);
- it also gets `warnings`, such as a period the data doesn't cover (`copilot.checks`, ADR-0036)
  or days whose rows never arrived (`copilot.gaps`, ADR-0043);
- a number is held back if a check of the platform failed for a table behind it
  (`copilot.verdicts`, ADR-0037);
- `run_sql` reads rows of the platform's `tables`, for what no certified metric answers. It is the
  copilot's own (`copilot.sql_tool`), checked and labelled uncertified (ADR-0033);
- `compare_periods` compares a certified metric in two periods. It is the copilot's own
  (`copilot.compare`), from the platform's numbers, with all of the above (ADR-0040);
- the queries and results need the graph: without it they answer `graph_unavailable`;
- each query gets a line in a log (`copilot.query_log`).

Who is asking is settled at startup (`copilot.profile`), never by a tool's parameter. `get_context`
answers for the asker's team.

    python packages/copilot/server.py <deployment folder>    (`make mcp`)
    python packages/copilot/server.py <deployment folder> --config [user]    (`make mcp-config`)

stdout carries the MCP protocol: logs go to stderr.
"""

import asyncio
import datetime as dt
import difflib
import json
import os
import sys
from contextlib import AsyncExitStack
from pathlib import Path

# Claude starts this file by its path, with next to no environment.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import duckdb
from evals.platform import ROOT, Platform, find
from mcp import ClientSession, MCPError, StdioServerParameters, types
from mcp.client.stdio import stdio_client
from mcp.server.lowlevel import Server
from mcp.server.stdio import stdio_server

from copilot import checks, compare, gaps, query_log, sql_guard, verdicts
from copilot.context import (
    ContextError,
    certified_metrics,
    described_tables,
    get_context,
    pieces,
)
from copilot.profile import VARIABLE, Profile, ProfileError, resolve_profile
from copilot.sql_tool import FAILURES, ROWS, connect, run_sql

NAME = "metrics-copilot"
NOBODY = Profile()
# Whether Claude gets `run_sql`: it does if this isn't set, or is "on". Any other value turns it off.
SQL_VARIABLE = "COPILOT_SQL"
# Its argument is the pieces that `get_context` leaves out, for an eval run (ADR-0044).
OFF_OPTION = "--context-off"
# The error code of a call that never got an answer from the platform's server.
UNAVAILABLE = "platform_unavailable"
# How long the platform's server gets to answer one request, at startup and for a tool. Shorter than
# the 60 seconds the evals give this server (`evals.claude`), so that Claude reads what is wrong.
START_SECONDS = 20.0
CALL_SECONDS = 50.0
# How long finding out how recent the data is may take on top, for all its tables together.
UP_TO_SECONDS = 5.0
VERDICT_SECONDS = 3.0  # to read the results of the data checks
# The error code of a call that needs the knowledge graph when it can't be read.
NO_GRAPH = "graph_unavailable"
# Listed when the platform's server never started, so that a call can say why.
TOOLS = (
    "list_metrics",
    "describe_metric",
    "compile_metric_query",
    "run_metric_query",
    "get_experiment_results",
)
# The tools that take metric names, and those whose results hold numbers.
QUERIES = ("run_metric_query", "compile_metric_query")
NUMBERS = ("run_metric_query", "get_experiment_results")

# The rules Claude is told (ADR-0003, ADR-0004). We don't control its prompt in the app.
NOT_COVERED = (
    "If no certified metric fits the question, don't calculate one yourself; tell the user none "
    "covers it."
)
FIRST = "Call get_context first, with the user's question."
NEVER = (
    "Never calculate a metric that isn't certified, also not from other metrics: tell the user no "
    "certified metric covers it. A change, difference or share of a certified metric is fine."
)
ASK = (
    "Ask the user which meaning they want only when get_context says `ask_back: true`, and "
    "otherwise answer and state your assumption. One exception: if every team in `named_teams` is "
    'only an ordinary word in the question ("revenue growth", "revenue by product"), then whatever '
    "`ask_back` says, use `if_ordinary_word` and state its assumption, or ask when there is none."
)
CITE = "In the answer, name the metric or table from `source` and the time period of the numbers."
MEANS = (
    "Compare `definitions`, what each metric in the result counts, with the question's words. If the "
    "metric fits the question but differs in a detail, such as the date something counts on, the "
    "currency or what is left out, give the number as the answer and say the difference plainly. If "
    "the question names another currency than an amount is in, also say that the metric has no "
    "figure in that currency."
)
UP_TO = (
    "Every answer with a number also says what date the data goes up to: `data_up_to`, the latest "
    "day of each table behind the result. If the period asked about ends later, say that the "
    "numbers stop there. If it is null, say you don't know how recent the data is, and never assume "
    "a date."
)
# What `data_up_to` is for a table that gets a row only when something happens.
EVENTS_UP_TO = (
    "For an A/B test it is the last day a visitor first saw a test, so say it that way; on "
    "its own it is no reason to call the test unsettled or its data old. For a table of changes it "
    "is the day of the last one, so say that."
)
WARNINGS = (
    "Say everything in a result's `warnings` in the answer, next to the number it is about. If "
    "nothing was found, call only a sum or count zero, and only for days the data covers."
)
LEAVE_OUT = (
    "Leave out only a warning that can't matter: `cut_off` if they asked for the top few, "
    "`day_not_over` and `data_is_old` if the number is only of days before the one it names."
)
WHY = (
    "If the user asks why a number rose or fell, start with compare_periods. Say so if it didn't, "
    "or stayed inside its usual range. Then go through `moved_by` from get_context, the metrics that "
    "can move it: compare them for the same periods and the same part of the business. It says where "
    "to look, not that something happened. If one moved too, call get_context with its name for what "
    "can move that one. If a table lists product changes, look for those shortly before, to that "
    "page and part, and check whether the parts that didn't get the change moved as well. In the "
    "answer, say what you found, what speaks against it and what isn't known. If only the timing "
    "fits, say that this doesn't show it is the reason. If those without the change also stayed as "
    "usual, say that it points to the change but doesn't prove it. If nothing fits, say that the "
    "data doesn't show why. Only the metric's own parts and an A/B test can show a cause."
)
TEAMS = (
    "When get_context gives an `assumption`, state it in the answer. If the user asks for another "
    "team's definition, use that reading and name the team. Never add up or average two teams' "
    "definitions."
)
# Said where Claude is told that no certified metric fits, if it has `run_sql`.
ROWS_ONLY = (
    "Only if the question asks for no metric, but for single rows, how many there are, or a plain "
    "sum or average of them, run_sql may answer it."
)
UNCERTIFIED = (
    "Use run_sql only when no certified metric answers the question: a certified metric always comes "
    "first. If the user asks for a metric that isn't certified, such as MRR, churn or active "
    "customers, say that none covers it: don't work it out with run_sql, also not by counting the "
    "rows of a list. In the answer, call every figure and list from run_sql, or worked "
    "out from one, uncertified, work out none that wasn't asked for, name the table, and say what "
    "was added up, averaged or counted and for which rows. Don't call it by a metric's name."
)
INSTRUCTIONS = f"""\
Answers questions about business metrics from certified metric definitions. Queries are read-only.

{FIRST}
{NEVER}
{ASK}
{TEAMS}
{CITE}
{MEANS}
{UP_TO} {EVENTS_UP_TO}
{WARNINGS} {LEAVE_OUT}

Then use list_metrics to search the certified metrics, describe_metric for a definition and the
exact dimension names, and run_metric_query for numbers (group_by such as metric_time__month;
start and end are inclusive days). For an A/B test, use get_experiment_results. Amounts are in the
metric's `currency`.

{WHY}
"""
# Added to the platform's descriptions, after FIRST.
NOTES = {
    "run_metric_query": f"{NEVER} {CITE} {MEANS} {UP_TO} {WARNINGS} {LEAVE_OUT}",
    "get_experiment_results": f"{CITE} {MEANS} {UP_TO} {EVENTS_UP_TO} {WARNINGS} {LEAVE_OUT}",
}

READ_ONLY = types.ToolAnnotations(
    read_only_hint=True, destructive_hint=False, open_world_hint=False
)
CONTEXT_TOOL = types.Tool(
    name="get_context",
    description=(
        "Call this first, with the user's question in their words. Returns the certified metrics, "
        "dimensions and business terms the question names, the tables and decision records behind "
        "them, in `moved_by` the metrics that can move them, where `breakdowns_there` gives the "
        "other metric's name of a breakdown, and for a term with several meanings whether to ask which one is meant. It knows them "
        "by name and synonym only, so look in list_metrics for a metric it doesn't give. It runs no "
        f"query. {NEVER} {ASK}"
    ),
    input_schema={
        "type": "object",
        "properties": {"question": {"type": "string"}},
        "required": ["question"],
    },
    annotations=READ_ONLY,
)
SQL_TOOL = types.Tool(
    name="run_sql",
    description=(
        f"Reads rows of one table with a DuckDB SELECT, at most {ROWS}. {FIRST} {UNCERTIFIED} "
        # Without the rules that the instructions also hold, so that all the tables fit.
        f"{UP_TO} For product changes it is the last one's day. {WARNINGS} "
        "`column_definitions` says what the columns it read hold.\n\n"
        f"{sql_guard.SHAPE} {sql_guard.ALLOWED}"
    ),
    input_schema={
        "type": "object",
        "properties": {"sql": {"type": "string"}},
        "required": ["sql"],
    },
    annotations=READ_ONLY,
)
COMPARE_TOOL = types.Tool(
    name="compare_periods",
    description=(
        "Compares one certified metric in two periods and shows where the change comes from. Use it "
        "for why a number rose or fell, instead of many queries. It returns the `total` in both "
        "periods, the change of each part of every breakdown (`by`), and the largest days. "
        "`usual_week` is the lowest and highest of the last full weeks before the later period, and "
        "`weeks` says for each week of the later period whether it lies below, above or inside "
        "that range. If they all lie inside it, "
        "the later period is normal: then look for what was unusual in the earlier one, such as its "
        "largest days. When one day or one part stands out in either, compare again with only that "
        "day or part, to see what is in it. This "
        "shows where a change is and what it is made of. A cause outside the metric it can't show: "
        "compare the metrics in get_context's `moved_by` next, and don't make one up. Only for metrics that can be added up, so not for a rate. "
        f"{FIRST} {NEVER} {CITE} {MEANS} {UP_TO} {WARNINGS} {LEAVE_OUT}"
    ),
    input_schema={
        "type": "object",
        "properties": {
            "metric": {"type": "string"},
            "start": {"type": "string", "description": "First day of the later period."},
            "end": {"type": "string", "description": "Its last day, inclusive."},
            "before_start": {
                "type": "string",
                "description": "First day of the earlier period. Without it: as many days, just "
                "before `start`.",
            },
            "before_end": {"type": "string", "description": "Its last day, inclusive."},
            "where": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Filters, as run_metric_query takes them.",
            },
        },
        "required": ["metric", "start", "end"],
    },
    annotations=READ_ONLY,
)


def _result(payload: dict, *, is_error: bool = False) -> types.CallToolResult:
    text = types.TextContent(text=json.dumps(payload, ensure_ascii=False))
    return types.CallToolResult(content=[text], is_error=is_error)


def _error(code: str, message: str, **details) -> types.CallToolResult:
    return _result({"error": {"code": code, "message": message, **details}}, is_error=True)


def _no_graph(error: Exception) -> types.CallToolResult:
    return _error(NO_GRAPH, f"{error}\nRun `make graph` in {ROOT}.")


def context_result(
    arguments: dict | None,
    team: str | None = None,
    sql: bool = False,
    off: tuple[str, ...] = (),
) -> types.CallToolResult:
    question = str((arguments or {}).get("question", ""))
    try:
        context = get_context(question, team=team, off=off)
    except (ContextError, duckdb.Error) as error:
        return _no_graph(error)
    # Not when the question names a metric that the graph knows as not certified. It knows only some
    # names, so ROWS_ONLY itself says when SQL may be used.
    if sql and "message" in context and "not_certified" not in context:
        context["message"] += f" {ROWS_ONLY}"
    return _result(context)


def sql_result(
    arguments: dict | None, platform: Platform, profile: Profile = NOBODY
) -> types.CallToolResult:
    entry = query_log.Entry(SQL_TOOL.name, arguments, profile)
    sql = str((arguments or {}).get("sql", ""))
    versions, refused = [], False
    try:
        tables = described_tables(platform.tables)
        payload = run_sql(
            sql,
            platform.data_dir,
            tables,
            versions.append,
            platform.check_results,
            platform.daily_rows,
        )
        # The period is in the query's text, so only `data_up_to` can say what it doesn't cover.
        found = checks.warnings(
            payload,
            payload["data_up_to"],
            stale_after=platform.stale_after,
            unchecked=payload.pop("unchecked", ()),
        )
        [table] = payload["source"]["tables"]
        changes = gaps.changes_of(platform.counting_changes, table=table)
        days = [k["day"] for k in platform.daily_rows if table in k["tables"]]
        span = gaps.days_of(sql, days[0]) if days else (None, None)
        missing = payload.pop("gaps")
        if isinstance(missing, str):
            found.append(gaps.unchecked(missing))
            missing = []
        found += gaps.warnings(missing, changes, [span])
        result = _result({"warnings": found} | payload)
    except sql_guard.SqlError as error:
        result = _error(error.code, str(error))
        refused = error.code not in FAILURES
    except (ContextError, duckdb.Error) as error:
        result = _no_graph(error)
    entry.write(result, refused=refused, engine=("duckdb", versions[0]) if versions else None)
    return result


def sql_tool(platform: Platform) -> types.Tool:
    """`run_sql`, with the tables it reads as the graph describes them now."""
    try:
        tables = described_tables(platform.tables)
    except (ContextError, duckdb.Error):
        return SQL_TOOL  # a call says what is wrong
    lines = [
        # The platform's own text can end with the name again.
        f"{name}: {(table['description'] or '').removesuffix(f' Table {name}.')} Columns: {', '.join(table['columns'])}."
        for name, table in tables.items()
    ]
    description = "\n\n".join([SQL_TOOL.description, *lines])
    return SQL_TOOL.model_copy(update={"description": description})


def _unknown(asked: object, certified: dict) -> types.CallToolResult | None:
    """The refusal of a query for anything but certified metrics, or None."""
    if not isinstance(asked, list) or not all(isinstance(name, str) for name in asked):
        return _error("invalid_query", "`metrics` is a list of metric names.")
    unknown = [name for name in asked if name not in certified]
    if not unknown:
        return None
    names = {text.lower(): name for name, metric in certified.items() for text in metric["names"]}
    closest = [
        names[match] for name in unknown for match in difflib.get_close_matches(name.lower(), names)
    ]
    return _error(
        "unknown_metric",
        f"Not certified: {', '.join(unknown)}. {NOT_COVERED}",
        closest=list(dict.fromkeys(closest)),
    )


def _source(metrics: list[str], certified: dict) -> dict:
    tables = sorted({table for name in metrics for table in certified[name]["tables"]})
    return {"certified": True, "metrics": metrics, "tables": tables}


def _with(result: types.CallToolResult, payload: dict) -> types.CallToolResult:
    """`result` with `payload` in place of what it holds."""
    changed = _result(payload)
    if result.structured_content is not None:
        changed.structured_content = payload
    return changed


async def _days(
    session: ClientSession, tables: list[str], certified: dict, seconds: float, *, first=False
) -> dict:
    """The latest day of each of `tables`, or the `first` one, or None where that can't be told.

    Asked for each result: the lake can be loaded again while this server runs.
    """
    days = dict.fromkeys(tables)
    for table in tables:
        query = {
            "metrics": [name for name, metric in certified.items() if metric["tables"] == [table]],
            "group_by": ["metric_time__day"],
            "order_by": ["metric_time__day" if first else "-metric_time__day"],
            "limit": 1,
        }
        try:
            result = await session.call_tool(
                "run_metric_query", query, read_timeout_seconds=seconds / len(tables)
            )
        except MCPError:
            continue
        rows = [] if result.is_error else json.loads(result.content[0].text)["rows"]
        if rows and rows[0][0]:
            days[table] = rows[0][0][:10]
    return days


def _verdicts(
    platform: Platform | None, tables: list[str], arguments: dict | None
) -> tuple[dict, list[str]]:
    """`verdicts.read` for the days behind a query of these `arguments`."""
    if not platform or not platform.check_results:
        return {}, []
    asked = arguments or {}
    days = (checks.date_of(asked.get(name)) for name in ("start", "end"))
    con = connect(platform.data_dir)
    try:
        days = verdicts.whole_periods(*days, asked.get("group_by"))
        return verdicts.read(con, platform.check_results, tables, *days)
    finally:
        con.close()


def _gaps(platform: Platform | None, asked: list[str]) -> list[gaps.Gap]:
    """`gaps.read` for the metrics `asked`."""
    if not platform or not any(set(asked) & set(k["metrics"]) for k in platform.daily_rows):
        return []
    con = connect(platform.data_dir)
    try:
        return gaps.read(con, platform.daily_rows, metrics=asked)
    finally:
        con.close()


async def _behind(
    session: ClientSession,
    asked: list[str],
    certified: dict,
    platform: Platform | None,
    queries: list[dict | None],
    dated: object,
) -> tuple[dict, dict, list[str], list[dict]] | types.CallToolResult:
    """What goes with the numbers of the metrics `asked`: the fields to add, the first day of each
    table if the queries are `dated`, the tables nobody vouches for, and the warnings about missing
    days and changed counts. Or why they are held back.

    Called before the numbers, so that a load in between can't make the date newer than they are.
    """
    source = _source(asked, certified)
    tables = source["tables"]
    failed, unchecked = {}, []

    async def look() -> tuple[list[gaps.Gap], list[dict]]:
        try:
            reading = asyncio.to_thread(_gaps, platform, asked)
            return await asyncio.wait_for(reading, VERDICT_SECONDS), []
        except (sql_guard.SqlError, duckdb.Error, TimeoutError) as error:
            return [], [gaps.unchecked(str(error) or "it took too long")]

    async def read() -> None:
        for query in queries:
            wrong, unsure = await asyncio.to_thread(_verdicts, platform, tables, query)
            for table, found in wrong.items():
                known = failed.setdefault(table, {})
                for check, days in found.items():
                    both = (*days, *known.get(check, days))
                    known[check] = min(both), max(both)
            unchecked.extend(table for table in unsure if table not in unchecked)

    try:
        (missing, not_looked), _ = await asyncio.gather(
            look(), asyncio.wait_for(read(), VERDICT_SECONDS)
        )
    except (sql_guard.SqlError, duckdb.Error, TimeoutError) as error:
        why = str(error) or f"it took longer than {VERDICT_SECONDS:g} seconds"
        return _error(
            verdicts.UNREADABLE,
            "Couldn't read whether the data checks passed, so the number is held back: "
            f"{why}. The data may be loading right now. Try once more, then tell the user.",
        )
    if failed:
        return _error(verdicts.FAILED, verdicts.refusal(failed))
    seconds = UP_TO_SECONDS / (2 if dated else 1)
    up_to = await _days(session, tables, certified, seconds)
    since = await _days(session, tables, certified, seconds, first=True) if dated else {}
    definitions = {m: text for m in asked if (text := certified[m]["definition"])}
    spans = [
        verdicts.whole_periods(
            *(checks.date_of((query or {}).get(name)) for name in ("start", "end")),
            (query or {}).get("group_by"),
        )
        for query in queries
    ]
    changes = gaps.changes_of(platform.counting_changes, metrics=asked) if platform else []
    about_days = not_looked + gaps.warnings(missing, changes, spans)
    added = {"source": source, "data_up_to": up_to, "definitions": definitions}
    return added, since, unchecked, about_days


class _Failed(Exception):
    """A query of a comparison that the platform turned down."""

    def __init__(self, result: types.CallToolResult) -> None:
        self.result = result


def _periods(arguments: dict) -> tuple[compare.Span, compare.Span]:
    """The earlier and the later period. The days just before, as many, if no earlier is given."""

    def day(name: str) -> dt.date:
        try:
            return dt.date.fromisoformat(arguments[name])
        except (KeyError, TypeError, ValueError):
            raise ValueError(f"`{name}` is a day, such as 2026-11-01.") from None

    start, end = day("start"), day("end")
    if arguments.get("before_start") or arguments.get("before_end"):
        before = day("before_start"), day("before_end")
    else:
        before = start - (end - start) - compare.DAY, start - compare.DAY
    if before[0] > before[1] or start > end:
        raise ValueError("A period ends on or after the day it starts.")
    if before[1] >= start:
        raise ValueError("The earlier period has to end before the later one starts.")
    return before, (start, end)


async def compare_periods(
    session: ClientSession,
    arguments: dict | None,
    platform: Platform | None = None,
    ran: list[str] | None = None,
) -> types.CallToolResult:
    """`compare.compare` with all that goes with a certified number. `ran` gets the SQL."""
    arguments = arguments or {}
    try:
        certified = certified_metrics()
    except (ContextError, duckdb.Error) as error:
        return _no_graph(error)
    metric, where = arguments.get("metric"), arguments.get("where")
    if refusal := _unknown([metric], certified):
        return refusal
    if not certified[metric]["additive"]:
        return _error(
            "not_additive",
            f"{metric} can't be added up over days and parts, so it can't be compared here. Use "
            "run_metric_query for each period, or compare the metrics it is made of.",
        )
    try:
        before, after = _periods(arguments)
        weeks = compare.weeks_before(after[0], dt.date.min)
        full_weeks = after[1] - after[0] >= 6 * compare.DAY
    except (ValueError, OverflowError) as error:
        return _error("invalid_query", str(error))

    async def ask(query: dict) -> dict:
        result = await session.call_tool(
            "run_metric_query", query, read_timeout_seconds=CALL_SECONDS
        )
        if result.is_error:
            raise _Failed(result)
        payload = json.loads(result.content[0].text)
        if ran is not None:
            ran.append(payload["sql"])
        return payload

    def query(span: compare.Span) -> dict:
        return {"start": str(span[0]), "end": str(span[1])}

    try:
        async with asyncio.timeout(CALL_SECONDS):
            spans = [before, after, *([(weeks[0][0], weeks[-1][1])] if full_weeks else [])]
            asked = [query(span) for span in spans]
            found = await _behind(session, [metric], certified, platform, asked, dated=True)
            if isinstance(found, types.CallToolResult):
                return found
            added, since, unchecked, warned = found
            up_to = added["data_up_to"]
            firsts, lasts = ([checks.date_of(d) for d in days.values()] for days in (since, up_to))
            begins = None if None in firsts else max(firsts)
            ends = None if None in lasts else min(lasts)
            yesterday = dt.date.today() - compare.DAY  # today can still grow
            payload = await compare.compare(
                ask,
                metric,
                certified[metric]["breakdowns"],
                before,
                after,
                where,
                begins,
                ends and min(ends, yesterday),
            )
    except _Failed as error:
        return error.result
    except ValueError as error:
        return _error("invalid_query", str(error))
    except TimeoutError:
        return _too_slow(COMPARE_TOOL.name)
    for name, span in (("before", before), ("after", after)):
        days = payload["largest_days"][name]
        found = checks.warnings(
            {"rows": days},
            up_to,
            first=since,
            **query(span),
            stale_after=platform and platform.stale_after,
            unchecked=unchecked,
        )
        for warning in found:
            if warning["code"] == "nothing_found":
                warning["message"] = f"From {span[0]} to {span[1]}: {warning['message']}"
        warned += found
    lengths = [
        max((min(span[1], ends or span[1]) - max(span[0], begins or span[0])).days + 1, 0)
        for span in (before, after)
    ]
    if lengths[0] != lengths[1]:
        message = (
            f"The data covers {lengths[0]} days of the earlier period and {lengths[1]} of the "
            "later one, so part of the change is only that."
        )
        warned.append({"code": "periods_differ", "message": message})
    if full_weeks and (count := len(payload["usual_weeks"])) < compare.WEEKS:
        message = (
            f"What is usual rests on {count} weeks instead of {compare.WEEKS}: the data starts then."
            if count
            else "What is usual isn't known: the data has no full week before the later period, or none in it."
        )
        warned.append({"code": "few_usual_weeks", "message": message})
    warned = list({warning["message"]: warning for warning in warned}.values())
    return _result(added | {"warnings": warned} | payload)


async def forward(
    session: ClientSession,
    name: str,
    arguments: dict | None,
    sql: bool = False,
    platform: Platform | None = None,
) -> types.CallToolResult:
    """One call of a platform tool, checked before and added to after."""
    certified = {}
    if name in (*QUERIES, *NUMBERS):
        try:
            certified = certified_metrics()
        except (ContextError, duckdb.Error) as error:
            return _no_graph(error)
    if name in QUERIES:
        asked = (arguments or {}).get("metrics")
        if refusal := _unknown(asked, certified):
            return refusal

    added = {}
    if name in NUMBERS:
        if name == "get_experiment_results":
            # The metrics of experiments: those that can be split by experiment and variant.
            asked = [
                n for n, m in certified.items() if {"experiment", "variant"} <= m["dimensions"]
            ]
        start, end = ((arguments or {}).get(name) for name in ("start", "end"))
        found = await _behind(session, asked, certified, platform, [arguments], start or end)
        if isinstance(found, types.CallToolResult):
            return found
        added, since, unchecked, about_days = found

    result = await session.call_tool(name, arguments, read_timeout_seconds=CALL_SECONDS)
    if result.is_error or name not in (*NUMBERS, "list_metrics"):
        return result
    payload = json.loads(result.content[0].text)
    if name == "list_metrics":
        if payload["metrics"]:
            return result
        message = f"No metric matches this search. {NOT_COVERED}" + (f" {ROWS_ONLY}" if sql else "")
        return _with(result, payload | {"message": message})
    added["warnings"] = checks.warnings(
        payload,
        added["data_up_to"],
        first=since,
        start=start,
        end=end,
        group_by=(arguments or {}).get("group_by"),
        stale_after=platform and platform.stale_after,
        unchecked=unchecked,
    )
    added["warnings"] += about_days
    # First, so that a result that is cut off still has them.
    return _with(result, added | payload)


def _described(tool: types.Tool) -> types.Tool:
    note = f"{FIRST} {NOTES.get(tool.name, '')}".strip()
    description = f"{tool.description}\n\n{note}" if tool.description else note
    return tool.model_copy(update={"description": description})


def _too_slow(name: str) -> types.CallToolResult:
    """The platform's server may still be fine: other calls can work."""
    return _error(
        UNAVAILABLE,
        f"The data platform didn't answer {name} within {CALL_SECONDS:g} seconds. Try once more, "
        "with a shorter period or fewer dimensions if it was a query. If that fails too, run "
        f"`make connect` in {ROOT} to see what is wrong, then restart this server (in Claude "
        "Desktop, quit the app and open it again).",
    )


def _why(error: Exception) -> str:
    if isinstance(error, MCPError) and error.code == types.REQUEST_TIMEOUT:
        return f"it didn't answer within {START_SECONDS:g} seconds."
    return str(error)


def _unavailable(why: str) -> str:
    message = (
        f"The data platform's MCP server isn't available: {why}\n"
        f"Run `make connect` in {ROOT} to see what is wrong, then restart this server (in Claude "
        "Desktop, quit the app and open it again)."
    )
    return json.dumps({"error": {"code": UNAVAILABLE, "message": message}})


async def serve(deployment: Path, profile: Profile, off: tuple[str, ...] = ()) -> None:
    if profile.team:
        print(f"Asking as {profile.user}, team {profile.team}.", file=sys.stderr, flush=True)
    async with AsyncExitStack() as stack:
        session, why = None, ""
        with_sql = os.environ.get(SQL_VARIABLE, "on") in ("", "on")
        try:
            platform = find(deployment)
            params = StdioServerParameters(
                command=str(platform.python), args=[str(platform.server)], env=platform.env()
            )
            streams = await stack.enter_async_context(stdio_client(params))
            # The results are passed on, not checked here.
            client = ClientSession(
                *streams, read_timeout_seconds=START_SECONDS, validate_tool_results=False
            )
            session = await stack.enter_async_context(client)
            await session.initialize()
            instructions = INSTRUCTIONS + (f"\n{UNCERTIFIED}\n" if with_sql else "")
            tools = [_described(tool) for tool in (await session.list_tools()).tools]
        except Exception as error:  # noqa: BLE001 - whatever it is, the tools say it
            session, why = None, _why(error)
            instructions = _unavailable(why)
            tools = [types.Tool(name=name, input_schema={"type": "object"}) for name in TOOLS]
            print(instructions, file=sys.stderr, flush=True)

        async def list_tools(_context, _params) -> types.ListToolsResult:
            sql_tools = []
            if with_sql:
                sql_tools = [sql_tool(platform) if session else SQL_TOOL]
            return types.ListToolsResult(tools=[*tools, COMPARE_TOOL, *sql_tools, CONTEXT_TOOL])

        async def call_tool(_context, params) -> types.CallToolResult:
            if params.name == CONTEXT_TOOL.name:
                return context_result(params.arguments, profile.team, with_sql, off)
            if session and with_sql and params.name == SQL_TOOL.name:
                return await asyncio.to_thread(sql_result, params.arguments, platform, profile)
            logged = (*NUMBERS, COMPARE_TOOL.name, *([SQL_TOOL.name] if with_sql else []))
            if params.name not in logged:
                return await platform_result(params)
            entry = query_log.Entry(params.name, params.arguments, profile)
            ran: list[str] = []
            result = await platform_result(params, ran)
            entry.write(result, sql=";\n\n".join(ran) or None)
            return result

        async def platform_result(params, ran=None) -> types.CallToolResult:
            reason = why
            if session:
                try:
                    if params.name == COMPARE_TOOL.name:
                        return await compare_periods(session, params.arguments, platform, ran)
                    return await forward(session, params.name, params.arguments, with_sql, platform)
                except MCPError as error:
                    if error.code == types.REQUEST_TIMEOUT:
                        return _too_slow(params.name)
                    if error.code != types.CONNECTION_CLOSED:
                        raise
                    reason = str(error)
            text = types.TextContent(text=_unavailable(reason))
            return types.CallToolResult(content=[text], is_error=True)

        server = Server(
            NAME, instructions=instructions, on_list_tools=list_tools, on_call_tool=call_tool
        )
        async with stdio_server() as (read, write):
            await server.run(read, write, server.create_initialization_options())


def command(deployment: Path, platform: Platform, user: str | None = None) -> dict:
    """How to start this server on `platform`, with absolute paths: an MCP config's entry.

    With a `user`, the entry says who is asking; with "", that nobody is, whatever the environment
    of the one who starts it holds.
    """
    env = {"METRICS_PLATFORM_DIR": str(platform.checkout)}
    if user is not None:
        env[VARIABLE] = user
    return {
        "command": sys.executable,
        "args": [str(Path(__file__).resolve()), str(deployment.resolve())],
        "env": env,
    }


def main(argv: list[str]) -> None:
    deployment = Path(argv[0])
    if argv[1:2] == ["--config"]:
        user = "".join(argv[2:]) or None
        entry = command(deployment, find(deployment), user)
        print(json.dumps({"mcpServers": {NAME: entry}}, indent=2))
    else:
        try:
            profile = resolve_profile(deployment)
            off = pieces("".join(argv[2:]) if argv[1:2] == [OFF_OPTION] else "")
        except (ProfileError, ValueError) as error:
            sys.exit(str(error))
        asyncio.run(serve(deployment, profile, off))


if __name__ == "__main__":
    main(sys.argv[1:])
