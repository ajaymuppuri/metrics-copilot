"""Whether an SQL query may run: what ADR-0033 lists is allowed, everything else is refused.

DuckDB parses the query, and `check` goes through every part of the result. Nothing runs here.
"""

import json
from collections.abc import Collection, Mapping

import duckdb

CATALOG = "lake"
LENGTH = 10_000  # characters of a query: a much longer one takes seconds to check
AGGREGATES = ("sum", "avg", "min", "max")
DATE_FUNCTIONS = ("date_trunc", "date_part")
LIKES = ("~~", "!~~", "~~*", "!~~*")  # LIKE, NOT LIKE, ILIKE, NOT ILIKE
COMPARISONS = tuple(
    f"COMPARE_{name}"
    for name in (
        "EQUAL",
        "NOTEQUAL",
        "LESSTHAN",
        "GREATERTHAN",
        "LESSTHANOREQUALTO",
        "GREATERTHANOREQUALTO",
    )
)
# BOOLEAN, because DuckDB reads `true` as a cast of 't'.
CONSTANT_CASTS = ("DATE", "TIMESTAMP", "BOOLEAN")

SHAPE = (
    "A query is one SELECT on one table, with WHERE, GROUP BY, HAVING, ORDER BY, LIMIT and OFFSET. "
    "Joins, subqueries, WITH, UNION and anything else are refused."
)
ALLOWED = (
    "Only count(*), and sum, avg, min and max of one plain column are allowed, with date_trunc and "
    "date_part for dates. In a filter: comparisons, BETWEEN, IN with constants, IS NULL, LIKE, AND, "
    "OR and NOT."
)
CALCULATION = (
    f"{ALLOWED} For any other calculation use a certified metric (list_metrics); if none fits, "
    "tell the user that no certified metric covers it."
)


class SqlError(Exception):
    """A query that may not run."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def check(sql: str, tables: Mapping[str, Collection[str]]) -> tuple[str, set[str]]:
    """The one of `tables` (schema.table, each with its columns) that `sql` reads, and which of its
    columns. Raises SqlError if the query may not run.
    """
    if len(sql) > LENGTH:
        raise SqlError("query_too_long", f"A query has at most {LENGTH} characters.")
    with duckdb.connect() as con:
        parsed = con.execute("SELECT json_serialize_sql(?)", [sql]).fetchone()[0]
    try:
        query = _query(json.loads(parsed), tables)
    except RecursionError:
        raise SqlError("shape_not_allowed", "The query is nested too deeply.") from None
    return query.table, query.read


def _query(parsed: dict, tables: Mapping[str, Collection[str]]) -> "_Query":
    if parsed["error"] or not parsed["statements"]:
        reason = parsed.get("error_message", "It is empty.")
        raise SqlError("not_a_select", f"This isn't a SELECT that DuckDB can read: {reason}")
    if len(parsed["statements"]) > 1:
        raise SqlError("multiple_statements", "Send one statement at a time.")
    [statement] = parsed["statements"]
    _rest(statement, "node")
    return _Query(statement["node"], tables)


def _rest(node: dict, *read: str, code: str = "shape_not_allowed", **usual) -> None:
    """Refuses a node if a part that the caller doesn't `read` holds anything but nothing or what
    is `usual`. That also refuses a part that a later DuckDB adds.
    """
    for key, value in node.items():
        if key in (*read, "type", "class", "query_location"):
            continue
        if value not in (None, "", False, []) and value != usual.get(key):
            raise SqlError(code, SHAPE if code == "shape_not_allowed" else CALCULATION)


class _Query:
    """One SELECT, checked part by part."""

    def __init__(self, node: dict, tables: Mapping[str, Collection[str]]):
        if node["type"] != "SELECT_NODE":
            raise SqlError("shape_not_allowed", SHAPE)
        self.table, self.prefixes = _table(node["from_table"], tables)
        self.columns = [column.lower() for column in tables[self.table]]
        self.read: set[str] = set()
        self.aliases = {item["alias"].lower() for item in node["select_list"]} - {""}

        for item in node["select_list"]:
            if item["class"] == "STAR":
                _rest(item, "alias", "relation_name")
                self.read = set(self.columns)
            elif _constant(item):
                raise SqlError("calculation_not_allowed", CALCULATION)
            else:
                self.value(item)
        if node["where_clause"]:
            self.filter(node["where_clause"])
        for item in node["group_expressions"]:
            self.value(item, self.aliases)
        if node["having"]:
            # DuckDB groups by a hidden column before an alias of the same name, and HAVING would
            # then test what it holds.
            grouped = {
                ".".join(i.get("column_names", [])).lower() for i in node["group_expressions"]
            }
            self.filter(node["having"], self.aliases - grouped)
        if len(node["group_sets"]) > 1:  # GROUPING SETS, ROLLUP and CUBE
            raise SqlError("shape_not_allowed", SHAPE)
        for modifier in node["modifiers"]:
            self.modifier(modifier)
        if node["aggregate_handling"] not in ("STANDARD_HANDLING", "FORCE_AGGREGATES"):
            raise SqlError("shape_not_allowed", SHAPE)
        read = ("select_list", "from_table", "where_clause", "having", "modifiers")
        groups = ("group_expressions", "group_sets", "aggregate_handling")
        _rest(node, *read, *groups, cte_map={"map": []})

    def modifier(self, node: dict) -> None:
        if node["type"] == "DISTINCT_MODIFIER":
            _rest(node)  # what is left is DISTINCT ON
        elif node["type"] == "ORDER_MODIFIER":
            _rest(node, "orders")
            for order in node["orders"]:
                _rest(order, "expression", "null_order")
                self.value(order["expression"], self.aliases)
        elif node["type"] == "LIMIT_MODIFIER":
            _rest(node, "limit", "offset")
            for number in (node["limit"], node["offset"]):
                if number and number["class"] != "CONSTANT":
                    raise SqlError("shape_not_allowed", SHAPE)
        else:
            raise SqlError("shape_not_allowed", SHAPE)

    def filter(self, node: dict, aliases: Collection[str] = ()) -> None:
        """A condition."""
        kind = node["type"]
        if node["class"] == "CONJUNCTION" or kind == "OPERATOR_NOT":
            _rest(node, "alias", "children")
            for child in node["children"]:
                self.filter(child, aliases)
        elif kind in COMPARISONS:
            _rest(node, "alias", "left", "right")
            self.value(node["left"], aliases)
            self.value(node["right"], aliases)
        elif kind == "COMPARE_BETWEEN":
            _rest(node, "alias", "input", "lower", "upper")
            for part in ("input", "lower", "upper"):
                self.value(node[part], aliases)
        elif kind in ("COMPARE_IN", "COMPARE_NOT_IN"):
            _rest(node, "alias", "children")
            value, *others = node["children"]
            self.value(value, aliases)
            if not all(_constant(other) for other in others):
                raise SqlError("calculation_not_allowed", CALCULATION)
        elif kind in ("OPERATOR_IS_NULL", "OPERATOR_IS_NOT_NULL"):
            _rest(node, "alias", "children")
            self.value(node["children"][0], aliases)
        elif node["class"] == "FUNCTION" and node["function_name"] in LIKES:
            self.function(node)
            for child in node["children"]:
                self.value(child, aliases)
        else:
            self.value(node, aliases)

    def value(self, node: dict, aliases: Collection[str] = ()) -> None:
        """A column, a constant, a date function or an aggregate. DuckDB itself refuses an
        aggregate where none can stand. `aliases` can stand for a column in GROUP BY and ORDER BY,
        and in HAVING if they aren't in GROUP BY: elsewhere DuckDB would read a hidden column of that name, such as `filename`.
        """
        if _constant(node):
            return
        if node["class"] == "COLUMN_REF":
            self.column(node, aliases)
            return
        if node["class"] != "FUNCTION":
            _refuse(node)
        self.function(node)
        name, children = node["function_name"], node["children"]
        if name == "count_star" and not children:
            pass
        elif name in AGGREGATES and [child["class"] for child in children] == ["COLUMN_REF"]:
            self.column(children[0])
        elif name in DATE_FUNCTIONS and len(children) == 2 and children[0]["class"] == "CONSTANT":
            if not _constant(children[1]):
                if children[1]["class"] != "COLUMN_REF":
                    _refuse(children[1])
                self.column(children[1])
        else:
            _refuse(node)

    def function(self, node: dict) -> None:
        """The parts of a function call other than its name and what goes in."""
        if node["filter"]:
            self.filter(node["filter"])
        _rest(
            node,
            *("alias", "function_name", "children", "filter", "is_operator"),
            code="calculation_not_allowed",
            schema="main",  # DuckDB adds it to `extract`
            order_bys={"type": "ORDER_MODIFIER", "orders": []},
        )

    def column(self, node: dict, aliases: Collection[str] = ()) -> None:
        """Without this, `current_user` would pass: DuckDB reads it as a column."""
        *prefix, name = (part.lower() for part in node["column_names"])
        if not prefix and name in aliases:
            return
        if name not in self.columns or (prefix and ".".join(prefix) not in self.prefixes):
            message = f"{'.'.join(node['column_names'])} isn't a column of {self.table}. "
            if not prefix and name in self.aliases:
                message = (
                    f"{name} is an alias. It can't be used here, nor in HAVING if it is in GROUP BY: "
                    "filter rows with WHERE. "
                )
            raise SqlError(
                "column_not_found", message + f"{self.table} has {', '.join(self.columns)}."
            )
        self.read.add(name)


def _table(node: dict, tables: Mapping[str, Collection[str]]) -> tuple[str, set[str]]:
    """The table a query reads, and what can stand before its columns."""
    if node["type"] not in ("BASE_TABLE", "TABLE_FUNCTION", "EMPTY"):
        raise SqlError("shape_not_allowed", SHAPE)
    schema, table = node.get("schema_name", "").lower(), node.get("table_name", "").lower()
    name = f"{schema}.{table}"
    allowed = node["type"] == "BASE_TABLE" and name in tables
    if not allowed or node["catalog_name"].lower() not in ("", CATALOG) or node["at_clause"]:
        message = f"Read one of {', '.join(tables)}, with the schema in front, as it is now."
        raise SqlError("table_not_allowed", message)
    _rest(node, "alias", "schema_name", "table_name", "catalog_name")
    alias = node["alias"].lower()
    return name, {alias} if alias else {table, name, f"{CATALOG}.{name}"}


def _constant(node: dict) -> bool:
    """A number, a text, NULL, `true`, or a date such as DATE '2026-11-02'."""
    if node["class"] == "CAST" and node["cast_type"]["id"] in CONSTANT_CASTS:
        return node["child"]["class"] == "CONSTANT"
    return node["class"] == "CONSTANT"


def _refuse(node: dict) -> None:
    if node["class"] == "SUBQUERY":
        raise SqlError("shape_not_allowed", SHAPE)
    raise SqlError("calculation_not_allowed", CALCULATION)
