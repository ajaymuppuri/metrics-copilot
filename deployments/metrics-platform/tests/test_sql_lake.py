"""`run_sql` on the connected lake. What the guard refuses is tested in tests/test_sql_guard.py."""

import asyncio
import json
import os
from dataclasses import replace
from pathlib import Path

import duckdb
import pytest
from copilot import query_log, sql_tool, verdicts
from copilot import server as copilot
from copilot.context import described_tables
from copilot.graph import build
from copilot.profile import Profile
from copilot.sql_guard import SqlError
from evals.agent import mcp_server
from evals.platform import find
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

pytestmark = pytest.mark.filterwarnings("ignore:.*not the pinned:UserWarning")
DEPLOYMENT = Path(__file__).resolve().parents[1]
EVENTS = "core_metrics.revenue_events"
# What a client may be given of a tool's description and of the instructions: Claude Code cuts
# both off after this many characters.
DESCRIPTION = 4096
SLOW = "SELECT count(*) FROM range(1000000000) a, range(1000) b"


@pytest.fixture(scope="module")
def platform():
    return find(DEPLOYMENT)


@pytest.fixture(scope="module")
def graph(platform, tmp_path_factory):
    path = tmp_path_factory.mktemp("graph") / "context.duckdb"
    build(platform, path, DEPLOYMENT / "glossary.yaml")
    return path


@pytest.fixture(autouse=True)
def use_graph(graph, monkeypatch):
    monkeypatch.setattr("copilot.context.GRAPH", graph)


@pytest.fixture(autouse=True)
def log(tmp_path, monkeypatch):
    """Reads the lines of the query log, which is a new one for each test."""
    path = tmp_path / "logs" / "queries.jsonl"
    monkeypatch.setenv(query_log.VARIABLE, str(path))
    return lambda: [json.loads(line) for line in path.read_text().splitlines()]


@pytest.fixture
def run(platform):
    return lambda sql: sql_tool.run_sql(sql, platform.data_dir, described_tables(platform.tables))


@pytest.fixture(scope="module")
def events(platform):
    """Every row, to calculate from in Python."""
    with sql_tool.connect(platform.data_dir) as con:
        cursor = con.execute(f"SELECT * FROM {EVENTS}")
        names = [column[0] for column in cursor.description]
        return [dict(zip(names, row, strict=True)) for row in cursor.fetchall()]


@pytest.fixture
def unguarded(monkeypatch):
    monkeypatch.setattr(sql_tool, "check", lambda sql, tables: (EVENTS, set()))


def test_the_graph_describes_every_table_claude_may_read(platform):
    tables = described_tables(platform.tables)
    assert list(tables) == list(platform.tables)
    with sql_tool.connect(platform.data_dir) as con:
        for name, table in tables.items():
            in_lake = [column[0] for column in con.execute(f"DESCRIBE {name}").fetchall()]
            assert sorted(table["columns"]) == sorted(in_lake)
            assert table["description"] and all(table["columns"].values())


def test_rows_of_a_day(run, events):
    refunds = [row for row in events if row["event_type"] == "refund"]
    day = max(row["event_date"] for row in refunds)
    expected = sorted(
        [row["account_id"], float(row["amount_eur"])] for row in refunds if row["event_date"] == day
    )
    result = run(
        f"SELECT account_id, amount_eur FROM {EVENTS} "
        f"WHERE event_type = 'refund' AND event_date = DATE '{day}' ORDER BY 1, 2"
    )
    assert result["rows"] == expected != []
    assert result["columns"] == ["account_id", "amount_eur"]
    assert not result["truncated"]


def test_a_count_a_sum_and_an_average(run, events):
    paid = [row["amount_eur"] for row in events if row["event_type"] == "card_payment"]
    [[count, total, mean]] = run(
        "SELECT count(*), sum(amount_eur), avg(amount_eur) "
        f"FROM {EVENTS} WHERE event_type = 'card_payment'"
    )["rows"]
    assert count == len(paid) > 0
    assert total == float(sum(paid))
    assert mean == pytest.approx(float(sum(paid)) / count)


def test_a_result_says_that_it_is_uncertified_and_what_it_read(run, events):
    sql = f"SELECT event_type, sum(amount_eur) AS total FROM {EVENTS} GROUP BY event_type"
    result = run(sql)
    assert result["source"] == {"certified": False, "label": "uncertified", "tables": [EVENTS]}
    last = max(row["event_date"] for row in events)
    assert result["data_up_to"] == {EVENTS: last.isoformat()}
    assert list(result["column_definitions"]) == ["amount_eur", "event_type"]
    assert "EUR" in result["column_definitions"]["amount_eur"]
    assert result["sql"] == sql


def test_a_long_result_is_cut_off_and_says_so(run, events):
    assert len(events) > sql_tool.ROWS
    result = run(f"SELECT event_id FROM {EVENTS}")
    assert result["truncated"] and len(result["rows"]) == sql_tool.ROWS
    result = run(f"SELECT event_id FROM {EVENTS} LIMIT {sql_tool.ROWS}")
    assert not result["truncated"] and len(result["rows"]) == sql_tool.ROWS


@pytest.mark.parametrize("columns", ["*", "*, *", "*, *, *"])
def test_long_results_fit_what_claude_code_passes_on(platform, columns):
    # It saves a longer result to a file, which Claude can't open.
    for table in platform.tables:
        answer = copilot.sql_result({"sql": f"SELECT {columns} FROM {table}"}, platform)
        assert not answer.is_error
        assert len(answer.content[0].text) < 50_000
        result = json.loads(answer.content[0].text)
        assert result["rows"]
        assert result["truncated"] or len(result["rows"]) < sql_tool.ROWS


def test_a_result_with_very_many_columns_is_refused(run):
    with pytest.raises(SqlError) as refused:
        run(f"SELECT {', '.join(['*'] * 10)} FROM {EVENTS}")
    assert refused.value.code == "too_many_columns"


@pytest.mark.usefixtures("unguarded")
@pytest.mark.parametrize(
    "sql",
    [
        f"DELETE FROM {EVENTS}",
        "CREATE TABLE lake.core_metrics.mine (a INT)",
        "SELECT * FROM read_text('{outside}')",
        "COPY (SELECT 1) TO '{outside}'",
        "ATTACH '{outside}.db'",
        "SET enable_external_access = true",
    ],
)
def test_without_the_guard_the_connection_still_protects(run, tmp_path, sql):
    outside = tmp_path / "secret.txt"
    outside.write_text("secret")
    with pytest.raises(SqlError) as refused:
        run(sql.replace("{outside}", str(outside)))
    assert refused.value.code in ("query_failed", "not_a_select")
    assert outside.read_text() == "secret"
    assert list(tmp_path.iterdir()) == [outside]


@pytest.fixture
def small_lake(tmp_path):
    """A lake of the test's own, which a mistake may damage."""
    with duckdb.connect() as con:
        path = f"ducklake:sqlite:{tmp_path}/catalog.sqlite"
        con.execute(f"ATTACH '{path}' AS lake (DATA_PATH '{tmp_path}/lake/')")
        con.execute("CREATE SCHEMA lake.core_metrics")
        con.execute(f"CREATE TABLE lake.{EVENTS} AS SELECT 1 AS a FROM range(5000)")
    return tmp_path


@pytest.mark.usefixtures("unguarded")
@pytest.mark.parametrize(
    "sql",
    [
        "COPY (SELECT 1) TO '{lake}/catalog.sqlite'",
        "COPY (SELECT 1) TO '{lake}/lake/new.csv'",
        "ATTACH 'ducklake:sqlite:{lake}/catalog.sqlite' AS again",
        f"SELECT * FROM {EVENTS}; ATTACH 'ducklake:sqlite:{{lake}}/catalog.sqlite' AS again",
        "",
    ],
)
def test_without_the_guard_nothing_writes_in_the_lakes_folder(small_lake, sql):
    def files():
        return {p: p.read_bytes() for p in small_lake.rglob("*") if p.is_file()}

    before = files()
    assert len(before) > 1
    with pytest.raises(SqlError) as refused:
        sql_tool.run_sql(sql.replace("{lake}", str(small_lake)), small_lake, {})
    assert refused.value.code == "not_a_select"
    assert files() == before


def test_the_connections_settings_are_locked(platform):
    with sql_tool.connect(platform.data_dir) as con, pytest.raises(duckdb.Error, match="locked"):
        con.execute("SET memory_limit = '1GB'")


def test_a_query_that_takes_too_long_is_stopped(run, monkeypatch):
    with monkeypatch.context() as patch:
        patch.setattr(sql_tool, "check", lambda sql, tables: (EVENTS, set()))
        patch.setattr(sql_tool, "SECONDS", 0.3)
        with pytest.raises(SqlError) as stopped:
            run(SLOW)
    assert stopped.value.code == "timeout"
    assert run(f"SELECT count(*) FROM {EVENTS}")["rows"][0][0] > 0


def _error(answer) -> dict:
    assert answer.is_error
    return json.loads(answer.content[0].text)["error"]


def test_the_releases_and_the_use_of_the_product_can_be_read(platform):
    def ask(sql):
        return json.loads(copilot.sql_result({"sql": sql}, platform).content[0].text)

    releases = ask("SELECT * FROM core_metrics.product_changes ORDER BY event_date")
    assert releases["source"]["label"] == "uncertified"
    days = [row[releases["columns"].index("event_date")] for row in releases["rows"]]
    # The day of the last release, not how far the data goes.
    assert len(days) > 1 and releases["data_up_to"] == {"core_metrics.product_changes": days[-1]}
    [[clicks]] = ask(
        "SELECT count(*) FROM core_metrics.product_events WHERE page = 'add_ons' AND "
        "event_type = 'click'"
    )["rows"]
    assert clicks > 0


def test_errors_have_a_code(platform, tmp_path, monkeypatch):
    def code(sql, platform=platform):
        return _error(copilot.sql_result({"sql": sql}, platform))["code"]

    for table in ("base.accounts", "base.product_events", "core_metrics.metricflow_time_spine"):
        assert code(f"SELECT * FROM {table}") == "table_not_allowed"
    assert code(f"SELECT sum(event_type) FROM {EVENTS}") == "query_failed"
    assert _error(copilot.sql_result(None, platform))["code"] == "not_a_select"
    elsewhere = replace(platform, data_dir=tmp_path)
    assert code(f"SELECT * FROM {EVENTS}", elsewhere) == "lake_missing"
    (tmp_path / "catalog.sqlite").write_text("no catalog")
    assert code(f"SELECT * FROM {EVENTS}", elsewhere) == "lake_missing"
    monkeypatch.setattr("copilot.context.GRAPH", tmp_path / "context.duckdb")
    assert code(f"SELECT * FROM {EVENTS}") == copilot.NO_GRAPH


def test_the_log_says_what_ran_in_duckdb_and_what_was_refused(platform, log, monkeypatch):
    good = f"SELECT account_id FROM {EVENTS} WHERE event_type = 'refund' LIMIT 3"
    bad = f"SELECT sum(event_type) FROM {EVENTS}"
    answer = copilot.sql_result({"sql": good}, platform, Profile("sales-user", "sales"))
    for sql in ("SELECT * FROM base.accounts", bad):
        copilot.sql_result({"sql": sql}, platform)
    with monkeypatch.context() as patch:
        patch.setattr(sql_tool, "check", lambda sql, tables: (EVENTS, set()))
        copilot.sql_result({"sql": "SELECT 1; SELECT 2"}, platform)
        # Time enough to reach the query on a busy computer, with nothing to read before it.
        patch.setattr(sql_tool, "SECONDS", 1.5)
        copilot.sql_result({"sql": SLOW}, replace(platform, check_results=None, daily_rows=()))
    copilot.sql_result({"sql": good}, replace(platform, data_dir=Path("/nowhere")))
    # Finding the latest day can fail too, and then nothing was turned down.
    for error in (duckdb.IOException("broken"), duckdb.InterruptException("late")):
        with monkeypatch.context() as patch:

            def up_to(con, table, error=error):
                if isinstance(error, duckdb.InterruptException):
                    con.execute(SLOW)
                raise error

            patch.setattr(sql_tool, "_up_to", up_to)
            patch.setattr(sql_tool, "SECONDS", 0.3)
            copilot.sql_result({"sql": good}, platform)

    [ok, refused, failed, two, slow, no_lake, broken, late] = log()
    assert ok.pop("time").endswith("+00:00")
    assert 0 < ok.pop("seconds") < 10
    assert isinstance(ok.pop("warnings"), list)  # they depend on today
    assert ok == {
        "tool": "run_sql",
        "user": "sales-user",
        "team": "sales",
        "status": "ok",
        "error": None,
        "arguments": {"sql": good},
        "sql": good,
        "row_count": 3,
        "truncated": False,
        "engine": "duckdb",
        "engine_version": f"v{duckdb.__version__}",
    }
    for row in json.loads(answer.content[0].text)["rows"]:
        assert row[0] not in json.dumps(ok)

    def end(line):
        return line["status"], line["error"], line["engine"]

    assert end(refused) == ("refused", "table_not_allowed", None)
    assert refused["sql"] == "SELECT * FROM base.accounts"
    assert end(failed) == ("failed", "query_failed", "duckdb")
    assert end(two) == ("refused", "not_a_select", None)
    assert end(slow) == ("failed", "timeout", "duckdb")
    assert end(no_lake) == ("failed", "lake_missing", None)
    assert end(broken) == ("failed", "query_failed", None)
    assert end(late) == ("failed", "timeout", None)
    assert all(line.keys() == refused.keys() for line in log())


def test_the_log_has_the_platforms_queries_too(platform, graph, tmp_path):
    path = tmp_path / "served.jsonl"
    code = (
        "import sys; sys.path.insert(0, sys.argv[1]); from pathlib import Path; "
        "from copilot import context, server; context.GRAPH = Path(sys.argv[2]); "
        "server.main(sys.argv[3:])"
    )
    server = mcp_server("copilot", DEPLOYMENT, platform)
    packages = Path(copilot.__file__).parents[1]
    args = ["-c", code, str(packages), str(graph), *server.args[1:]]
    params = StdioServerParameters(
        command=server.command,
        args=args,
        env=os.environ | server.env | {query_log.VARIABLE: str(path)},
    )
    calls = [
        ("run_metric_query", {"metrics": ["refunds"]}),
        ("run_metric_query", {"metrics": ["mrr"]}),
        ("run_metric_query", {"metrics": ["refunds"], "group_by": ["nope"]}),
        ("run_metric_query", {"metrics": ["refunds"], "start": "soon"}),
        (
            "get_experiment_results",
            {"experiment": "pricing_button_text", "start": "2026-12-01", "end": "2026-11-01"},
        ),
        ("get_experiment_results", {"experiment": "nope", "sql": "SELECT 1"}),
        ("get_experiment_results", {}),
        ("run_sql", {"sql": f"SELECT count(*) FROM {EVENTS}"}),
        ("list_metrics", {}),
        ("compile_metric_query", {"metrics": ["refunds"]}),
        ("get_context", {"question": "refunds"}),
    ]

    async def ask():
        async with stdio_client(params) as streams, ClientSession(*streams) as session:
            await session.initialize()
            return [await session.call_tool(*call) for call in calls]

    results = asyncio.run(ask())
    lines = [json.loads(line) for line in path.read_text().splitlines()]
    assert [(line["tool"], line["arguments"]) for line in lines] == calls[:8]
    assert [(line["status"], line["error"]) for line in lines] == [
        ("ok", None),
        ("refused", "unknown_metric"),
        ("refused", "invalid_query"),
        ("refused", "invalid_date"),
        ("refused", "invalid_date_range"),
        ("failed", "unknown_experiment"),
        ("failed", "tool_error"),
        ("ok", None),
    ]
    assert lines[0]["sql"] == json.loads(results[0].content[0].text)["sql"]
    assert (lines[0]["row_count"], lines[0]["truncated"]) == (1, False)
    assert [line["sql"] for line in lines[1:7]] == [None] * 6
    # The platform doesn't say what it ran the query in.
    assert [line["engine"] for line in lines] == [None] * 7 + ["duckdb"]


def test_results_say_what_they_dont_cover(platform, events, log):
    nothing = f"SELECT event_id FROM {EVENTS} WHERE event_type = 'none'"
    month = {"start": "2026-11-10", "end": "2026-11-12"}
    calls = [
        ({"start": "2020-01-01", "end": "2020-01-31"}, {"starts_before_data", "nothing_found"}),
        (month | {"group_by": ["metric_time__month"]}, {"more_days_than_asked"}),
        ({"start": "2020-01-01", "end": "2040-12-31"}, {"starts_before_data", "ends_after_data"}),
    ]

    async def ask():
        params = StdioServerParameters(
            command=str(platform.python), args=[str(platform.server)], env=platform.env()
        )
        async with stdio_client(params) as streams, ClientSession(*streams) as session:
            await session.initialize()
            return [
                await copilot.forward(session, "run_metric_query", {"metrics": ["refunds"]} | asked)
                for asked, _ in calls
            ]

    def codes(answer):
        return {w["code"] for w in json.loads(answer.content[0].text)["warnings"]}

    today = {"day_not_over"}  # the lake may have been loaded today
    for answer, (_, expected) in zip(asyncio.run(ask()), calls, strict=True):
        assert codes(answer) - today == expected
    first = min(row["event_date"] for row in events)
    assert first.isoformat() in json.loads(answer.content[0].text)["warnings"][0]["message"]

    old = {"day_not_over", "data_is_old", "days_missing"}  # these name no days
    assert codes(copilot.sql_result({"sql": nothing}, platform)) - old == {"nothing_found"}
    long = copilot.sql_result({"sql": f"SELECT event_id FROM {EVENTS}"}, platform)
    assert codes(long) - old == {"cut_off"}
    assert "cut_off" in log()[-1]["warnings"]


def test_a_failed_check_holds_the_number_back(platform, small_lake, log):
    """On a lake of the test's own: the connected one isn't written to."""
    broken = replace(platform, data_dir=small_lake, daily_rows=())
    ask = {"sql": f"SELECT count(*) AS n FROM {EVENTS}"}

    def record(statement):
        with duckdb.connect() as con:
            con.execute(f"ATTACH 'ducklake:sqlite:{small_lake}/catalog.sqlite' AS lake")
            con.execute(statement)

    record(f"CREATE OR REPLACE TABLE lake.{EVENTS} AS SELECT 'x' AS event_id FROM range(5)")
    answer = json.loads(copilot.sql_result(ask, broken).content[0].text)
    assert [w["code"] for w in answer["warnings"]] == ["not_checked"]
    assert answer["rows"] == [[5]] and "unchecked" not in answer

    # The table as the connected platform makes it.
    with sql_tool.connect(platform.data_dir) as con:
        columns = con.execute(f"DESCRIBE {platform.check_results}").fetchall()
    record("CREATE SCHEMA lake.checks")
    typed = ", ".join(f"{name} {kind}" for name, kind, *_ in columns)
    record(f"CREATE TABLE lake.{platform.check_results} ({typed})")
    row = f"now()::TIMESTAMP AS run_at, '{EVENTS}' AS table_name, 'matches_raw' AS check_name"
    insert = f"INSERT INTO lake.{platform.check_results} BY NAME SELECT {row}"

    record(f"{insert}, 'fail' AS status")
    error = _error(copilot.sql_result(ask, broken))
    assert error["code"] == "check_failed" and f"{EVENTS}: matches_raw" in error["message"]
    line = log()[-1]
    assert (line["status"], line["error"], line["engine"]) == ("refused", "check_failed", None)

    async def metric(asked):
        arguments = {"metrics": ["refunds"]} | asked
        return await copilot.forward(None, "run_metric_query", arguments, platform=broken)

    tables = copilot.certified_metrics()["refunds"]["tables"]
    record(f"{insert.replace(EVENTS, tables[0])}, 'fail' AS status")
    assert _error(asyncio.run(metric({})))["code"] == "check_failed"

    # Only one day failed: a query by month that ends before it still adds it up.
    record(f"{insert.replace(EVENTS, tables[0])}, 'pass' AS status")
    days = "DATE '2026-11-20' AS from_day, DATE '2026-11-21' AS before_day"
    record(f"{insert.replace(EVENTS, tables[0])}, 'fail' AS status, {days}")
    asked = {"start": "2026-11-10", "end": "2026-11-12", "group_by": ["metric_time__month"]}
    assert "(2026-11-20)" in _error(asyncio.run(metric(asked)))["message"]

    record(f"{insert}, 'pass' AS status")
    answer = json.loads(copilot.sql_result(ask, broken).content[0].text)
    assert answer["warnings"] == [] and answer["rows"] == [[5]]


def test_the_connected_lake_has_a_passing_result_for_every_table(platform):
    with sql_tool.connect(platform.data_dir) as con:
        assert verdicts.read(con, platform.check_results, platform.tables) == ({}, [])


def test_an_answer_comes_even_if_the_log_cant_be_written(platform, tmp_path, monkeypatch, capsys):
    monkeypatch.setenv(query_log.VARIABLE, str(tmp_path))  # a folder
    answer = copilot.sql_result({"sql": f"SELECT count(*) FROM {EVENTS}"}, platform)
    assert not answer.is_error
    out, err = capsys.readouterr()
    assert out == "" and "Couldn't write" in err


def test_the_description_names_the_tables_and_fits(platform, tmp_path, monkeypatch):
    tool = copilot.sql_tool(platform)
    for name, table in described_tables(platform.tables).items():
        assert name in tool.description and all(c in tool.description for c in table["columns"])
    assert len(tool.description) <= DESCRIPTION
    assert len(copilot.INSTRUCTIONS + copilot.UNCERTIFIED) + 2 <= DESCRIPTION

    monkeypatch.setattr("copilot.context.GRAPH", tmp_path / "context.duckdb")
    assert copilot.sql_tool(platform) == copilot.SQL_TOOL


@pytest.mark.parametrize(("setting", "on"), [(None, True), ("off", False), ("0", False)])
def test_a_setting_turns_it_off(platform, setting, on):
    server = mcp_server("copilot", DEPLOYMENT, platform)
    assert server.env[copilot.SQL_VARIABLE] == "on"  # in an eval, whatever the shell says
    env = {k: v for k, v in (os.environ | server.env).items() if k != copilot.SQL_VARIABLE}
    env |= {copilot.SQL_VARIABLE: setting} if setting else {}

    async def ask():
        params = StdioServerParameters(command=server.command, args=server.args, env=env)
        async with stdio_client(params) as streams, ClientSession(*streams) as session:
            instructions = (await session.initialize()).instructions
            names = [tool.name for tool in (await session.list_tools()).tools]
            # No graph is built in the checkout, so a call that gets through may say so.
            answer = await session.call_tool("run_sql", {"sql": "SELECT 1"})
            search = await session.call_tool("list_metrics", {"search": "zzz"})
            return instructions, names, answer.content[0].text, search

    instructions, names, answer, search = asyncio.run(ask())
    assert names == [*copilot.TOOLS, "compare_periods", *(["run_sql"] if on else []), "get_context"]
    assert ("run_sql" in instructions) == (copilot.ROWS_ONLY in search.content[0].text) == on
    # Nothing matches, so Claude is told not to calculate it.
    assert search.structured_content["metrics"] == []
    assert copilot.NOT_COVERED in search.structured_content["message"]
    assert json.loads(search.content[0].text) == search.structured_content
    assert ("Unknown tool" in answer) == (not on)


@pytest.mark.parametrize(
    ("question", "sql", "told"),
    [
        ("Which accounts got money back?", True, True),
        ("Which accounts got money back?", False, False),
        ("What is our MRR?", True, False),
        ("What was net revenue?", True, False),
    ],
)
def test_get_context_points_to_it_only_when_no_metric_is_named(question, sql, told):
    answer = copilot.context_result({"question": question}, sql=sql)
    assert (copilot.ROWS_ONLY in answer.content[0].text) == told


def test_the_lake_is_only_read(platform):
    with sql_tool.connect(platform.data_dir) as con, pytest.raises(duckdb.Error):
        con.execute(f"INSERT INTO {EVENTS} SELECT * FROM {EVENTS}")
