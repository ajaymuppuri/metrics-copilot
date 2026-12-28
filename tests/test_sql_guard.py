"""The guard's rules (ADR-0033), on made-up tables. Nothing here reads a lake."""

import duckdb
import pytest
from copilot import sql_guard

TABLES = {
    "shop.sales": ["day", "account", "amount", "country", "paid"],
    "shop.visits": ["day", "visitor", "seen_at"],
}
S = "FROM shop.sales"

ACCEPTED = [
    f"SELECT * {S}",
    f"SELECT day, account AS who, amount {S} WHERE day = DATE '2026-11-02' ORDER BY amount DESC",
    "SELECT visitor FROM shop.visits WHERE seen_at >= TIMESTAMP '2026-11-02 10:00'",
    "SELECT s.account, s.* FROM lake.shop.sales AS s WHERE s.amount > 1.5",
    f"SELECT sales.account, shop.sales.day, lake.shop.sales.amount {S}",
    'select "ACCOUNT" from "SHOP"."Sales"',
    f"SELECT count(*), sum(amount), avg(amount), min(day), max(day) {S}",
    f"SELECT sum(amount) FILTER (WHERE country IN ('DE', 'FR')) {S}",
    f"SELECT country, count(*) AS n {S} GROUP BY country HAVING n > 1 AND sum(amount) > 0",
    f"SELECT country, count(*) {S} GROUP BY ALL ORDER BY 2 DESC NULLS LAST LIMIT 3 OFFSET 1",
    f"SELECT DISTINCT country {S}",
    f"SELECT country AS c, sum(amount) AS n {S} GROUP BY c HAVING n > 1 ORDER BY n",
    f"SELECT date_trunc('month', day) AS month, count(*) {S} GROUP BY month ORDER BY month",
    f"SELECT extract(month FROM day), date_part('year', day) {S}",
    f"SELECT day {S} WHERE day BETWEEN DATE '2026-11-01' AND '2026-11-30' AND NOT paid",
    f"SELECT day {S} WHERE paid = true OR country IS NULL OR account IS NOT NULL",
    f"SELECT day {S} WHERE country LIKE 'D%' AND country NOT ILIKE 'x' AND country NOT IN ('A')",
    f"SELECT day {S} -- a comment; SELECT 1",
]


@pytest.fixture(scope="module")
def con():
    with duckdb.connect() as con:
        con.execute("ATTACH ':memory:' AS lake; USE lake; CREATE SCHEMA shop")
        sales = "day DATE, account TEXT, amount DECIMAL(18,2), country TEXT, paid BOOLEAN"
        con.execute(f"CREATE TABLE shop.sales ({sales})")
        con.execute("CREATE TABLE shop.visits (day DATE, visitor TEXT, seen_at TIMESTAMP)")
        yield con


@pytest.mark.parametrize("sql", ACCEPTED)
def test_an_allowed_query_passes_and_runs(con, sql):
    table, _ = sql_guard.check(sql, TABLES)
    assert table == ("shop.visits" if "shop.visits" in sql else "shop.sales")
    con.execute(sql).fetchall()


@pytest.mark.parametrize(
    ("sql", "columns"),
    [
        (f"SELECT * {S}", set(TABLES["shop.sales"])),
        (f"SELECT count(*) {S}", set()),
        (f"SELECT sum(AMOUNT) AS n {S} WHERE paid GROUP BY country ORDER BY n", None),
        (f"SELECT date_trunc('day', day) {S} HAVING max(account) > 'a'", {"day", "account"}),
    ],
)
def test_the_columns_a_query_reads(sql, columns):
    assert sql_guard.check(sql, TABLES)[1] == (
        {"amount", "paid", "country"} if columns is None else columns
    )


def _code(sql: str) -> str:
    with pytest.raises(sql_guard.SqlError) as refused:
        sql_guard.check(sql, TABLES)
    return refused.value.code


@pytest.mark.parametrize(
    "sql",
    ["", "SELECT", "hello", "DELETE FROM shop.sales", "DROP TABLE shop.sales", "ATTACH 'x.db'"]
    + ["COPY shop.sales TO 'x.csv'", "INSTALL httpfs", "PRAGMA version", "SET threads = 1"],
)
def test_only_a_select_passes(sql):
    assert _code(sql) == "not_a_select"


@pytest.mark.parametrize("second", ["SELECT 1", f"/* x */ SELECT day {S}"])
def test_a_second_statement_is_refused(second):
    assert _code(f"SELECT day {S}; {second}") == "multiple_statements"


@pytest.mark.parametrize(
    "table",
    ["base.accounts", '"BASE"."accounts"', "sales", "other.shop.sales", "information_schema.tables"]
    + ["'x.csv'", "read_csv('x.csv')", "query('SELECT 1')", "duckdb_tables()", "range(3)"]
    + ["shop.sales AT (VERSION => 1)"],
)
def test_other_tables_are_refused(table):
    assert _code(f"SELECT * FROM {table}") == "table_not_allowed"


def test_a_query_without_a_table_is_refused():
    assert _code("SELECT 1") == "table_not_allowed"


@pytest.mark.parametrize(
    "sql",
    [
        # Each of these can hold a count of distinct values.
        f"SELECT count(*) FROM (SELECT DISTINCT account {S})",
        f"WITH a AS (SELECT DISTINCT account {S}) SELECT count(*) FROM a",
        f"WITH a AS (SELECT * FROM base.accounts) SELECT day {S}",
        "WITH sales AS (SELECT * FROM base.accounts) SELECT * FROM sales",
        f"SELECT account {S} UNION SELECT visitor FROM shop.visits",
        f"SELECT account {S} UNION ALL SELECT id FROM base.accounts",
        f"SELECT day {S} WHERE account IN (SELECT id FROM base.accounts)",
        f"SELECT day {S} WHERE EXISTS (SELECT 1 FROM base.accounts)",
        f"SELECT (SELECT count(*) FROM shop.visits) {S}",
        f"SELECT * {S} LIMIT (SELECT 1)",
        f"SELECT * {S} JOIN shop.visits USING (day)",
        f"SELECT * {S}, base.accounts",
        "SUMMARIZE shop.sales",
        "DESCRIBE shop.sales",
        "SHOW TABLES",
        "VALUES (1)",
        f"SELECT count(*) {S} USING SAMPLE 10%",
        f"SELECT count(*) {S} TABLESAMPLE 10%",
        f"SELECT * {S} LIMIT 10%",
        f"SELECT DISTINCT ON (country) day {S}",
        f"SELECT country, count(*) {S} GROUP BY ROLLUP (country)",
        f"SELECT country {S} GROUP BY GROUPING SETS ((country), ())",
        f"SELECT day {S} QUALIFY true",
        # A subquery in each place where a value can stand.
        f"SELECT day {S} WHERE (SELECT id FROM base.accounts) IS NULL",
        f"SELECT day {S} WHERE account BETWEEN 'a' AND (SELECT id FROM base.accounts)",
        f"SELECT day {S} WHERE account BETWEEN (SELECT id FROM base.accounts) AND 'b'",
        f"SELECT day {S} WHERE account LIKE (SELECT id FROM base.accounts)",
        f"SELECT day {S} WHERE account = (SELECT id FROM base.accounts)",
        f"SELECT day {S} WHERE (SELECT id FROM base.accounts) IN ('a')",
        f"SELECT date_part('day', (SELECT day FROM base.accounts)) {S}",
        f"SELECT count(*) {S} GROUP BY (SELECT id FROM base.accounts)",
        f"SELECT country {S} GROUP BY country HAVING (SELECT id FROM base.accounts) = 'a'",
        f"SELECT day {S} ORDER BY (SELECT id FROM base.accounts)",
        f"SELECT count(*) FILTER (WHERE account = (SELECT id FROM base.accounts)) {S}",
        f"SELECT * EXCLUDE (day) {S}",
        f"SELECT * REPLACE (1 AS day) {S}",
        f"SELECT COLUMNS('a.*') {S}",
        f"SELECT day {S} WHERE amount > $1",
    ],
)
def test_other_shapes_are_refused(sql):
    assert _code(sql) in ("shape_not_allowed", "table_not_allowed")


@pytest.mark.parametrize(
    "calculation",
    ["count(DISTINCT account)", "sum(DISTINCT amount)", "count(account)", "list(amount)"]
    + ["approx_count_distinct(account)", "median(amount)", "sum(amount) OVER ()", "SUM(amount * 2)"]
    + ["row_number() OVER ()", "string_agg(account ORDER BY day)", "sum(amount ORDER BY day)"]
    + ["sum(1)", "sum(amount) / count(*)", "amount + 1", "-amount", "avg(paid::int)", "day::text"]
    + ["avg(CASE WHEN paid THEN 1 ELSE 0 END)", "CASE WHEN paid THEN 1 END", "'2'::int", "[amount]"]
    + ["year(day)", "date_trunc('month', day + 1)", "getenv('HOME')", "INTERVAL 1 DAY", "1"]
    + [
        "concat('a', account)",
        "shop.sum(amount)",
        "date_part(account, day)",
        "date_part('day', day, day)",
    ]
    + ["date_trunc('day', '2'::int)"]
    + ["amount > 1", "coalesce(amount, 0)", "min(amount, 2)", "count(*) FILTER (WHERE amount+1>2)"],
)
def test_other_calculations_are_refused(calculation):
    assert _code(f"SELECT {calculation} {S}") == "calculation_not_allowed"


@pytest.mark.parametrize(
    "condition",
    [
        "day = (SELECT day FROM base.accounts)::date",
        "account::date = day",
        "amount + 1 IS NULL",
        "amount + 1 IN (1)",
        "amount + 1",
    ]
    + ["1 < amount + 1", "amount BETWEEN 1 AND amount + 1", "account LIKE concat('a', 'b')"]
    + ["amount + 1 > 2", "length(account) = 2", "amount IN (day, 1)", "day = '2026'::text"]
    + ["regexp_matches(account, 'a')", "amount IS DISTINCT FROM 1", "(day, account) = ('a', 'b')"],
)
def test_other_filters_are_refused(condition):
    assert _code(f"SELECT day {S} WHERE {condition}") == "calculation_not_allowed"
    assert _code(f"SELECT day {S} GROUP BY day HAVING {condition}") == "calculation_not_allowed"
    assert _code(f"SELECT day {S} WHERE paid OR NOT ({condition})") == "calculation_not_allowed"


@pytest.mark.parametrize(
    "name", ["secret", "current_user", "rowid", "x.day", "visits.day", "day.x"]
)
def test_a_name_that_is_no_column_of_the_table_is_refused(name):
    assert _code(f"SELECT {name} {S}") == "column_not_found"
    assert _code(f"SELECT day {S} ORDER BY {name}") == "column_not_found"
    assert _code(f"SELECT max({name}) {S}") == "column_not_found"
    assert _code(f"SELECT date_part('day', {name}) {S}") == "column_not_found"
    assert _code(f"SELECT day {S} WHERE {name} IS NULL") == "column_not_found"


def test_a_table_goes_by_its_alias():
    assert _code("SELECT sales.day FROM shop.sales AS s") == "column_not_found"


@pytest.mark.parametrize("name", ["rowid", "secret"])
@pytest.mark.parametrize(
    "sql",
    [
        "SELECT country AS {name}, {name}",
        "SELECT country AS {name}, sales.{name}",
        "SELECT country AS {name}, count(*) FILTER (WHERE {name} IS NULL)",
        "SELECT country AS {name}, max({name})",
        "SELECT country AS {name} FROM shop.sales WHERE {name} IS NULL",
        "SELECT country AS {name} FROM shop.sales ORDER BY sales.{name}",
        "SELECT country AS {name} FROM shop.sales GROUP BY 1 HAVING max({name}) > 1",
        "SELECT max(country) AS {name} FROM shop.sales GROUP BY {name} HAVING {name} > 'a'",
        "SELECT country AS {name} FROM shop.sales GROUP BY 1 HAVING count(*) FILTER (WHERE {name}) > 1",
    ],
)
def test_an_alias_opens_no_hidden_column(sql, name):
    # DuckDB has columns that no list shows, and reads them before an alias of the same name.
    sql = sql if "FROM" in sql else f"{sql} {S}"
    assert _code(sql.format(name=name)) == "column_not_found"


def test_an_alias_out_of_place_is_told_from_an_unknown_column():
    for sql in (
        f"SELECT amount AS n {S} WHERE n > 1",
        f"SELECT day AS d {S} GROUP BY d HAVING d > 'a'",
    ):
        with pytest.raises(sql_guard.SqlError, match="is an alias.*WHERE"):
            sql_guard.check(sql, TABLES)


def test_a_very_long_query_is_refused():
    sql = f"SELECT day {S} WHERE {' AND '.join(['paid'] * 2000)}"
    assert len(sql) > sql_guard.LENGTH
    assert _code(sql) == "query_too_long"


def test_an_aggregate_takes_no_alias():
    # Else a calculation could go into it under another name.
    sql = f"SELECT date_part('day', day) AS d, sum(d) {S}"
    assert _code(sql) == "column_not_found"


def test_a_part_that_duckdb_adds_later_is_refused():
    with pytest.raises(sql_guard.SqlError):
        sql_guard._rest({"type": "BASE_TABLE", "alias": "", "new": {"x": 1}}, "alias")


def test_a_query_nested_too_deeply_is_refused(monkeypatch):
    def too_deep(*_):
        raise RecursionError

    monkeypatch.setattr(sql_guard, "_query", too_deep)
    assert _code(f"SELECT day {S}") == "shape_not_allowed"


def test_a_refused_calculation_points_to_the_certified_metrics():
    with pytest.raises(sql_guard.SqlError, match="list_metrics"):
        sql_guard.check(f"SELECT count(DISTINCT account) {S}", TABLES)
