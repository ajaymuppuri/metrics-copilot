"""Run reference queries on the connected lake (ADR-0017): the checkout's own MetricsService,
with its own Python, read-only. An SQL query runs here, as Claude's do (`copilot.sql_tool`).
Grading and the reference check (#54) use it.
"""

import json
from collections.abc import Sequence
from typing import Any

from copilot import sql_tool
from copilot.sql_guard import SqlError

from evals.platform import Platform
from evals.spec import Query, SqlQuery

# One query that fails gives its error and the others still run.
RUN = """
import dataclasses, datetime as dt

def run(query):
    for key in ("start", "end"):
        query[key] = dt.date.fromisoformat(query[key]) if query[key] else None
    try:
        if "experiment" in query:
            return service.experiment_results(**{"key": query.pop("experiment"), **query})
        for key in ("metrics", "group_by", "where", "order_by"):
            query[key] = tuple(query[key])
        return dataclasses.asdict(service.run(MetricQuery(**query)))
    except Exception as error:
        return {"error": f"{getattr(error, 'code', type(error).__name__)}: {error}"}

result = {
    "metrics": service.list_metrics(),
    "results": [run(query) for query in json.loads(sys.argv[1])],
}
"""


def run(
    platform: Platform, queries: Sequence[Query]
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """The platform's metrics, as `list_metrics` gives them, and one result per query.

    A result has the shape the MCP server's tool returns for the same query: `columns`, `rows`
    and `truncated`, or an experiment's `variants` and `comparisons`. A query that failed gives
    `{"error": message}`. All but the SQL is one call into the checkout.
    """
    own = [query.model_dump(mode="json") for query in queries if not isinstance(query, SqlQuery)]
    result = platform.run(RUN, json.dumps(own))
    results = iter(result["results"])
    return result["metrics"], [
        _sql(platform, query.sql) if isinstance(query, SqlQuery) else next(results)
        for query in queries
    ]


def _sql(platform: Platform, sql: str) -> dict[str, Any]:
    try:
        # The columns from the lake itself, so that no graph is needed.
        with sql_tool.connect(platform.data_dir) as con:
            tables = {
                name: {"columns": {c[0]: "" for c in con.execute(f"DESCRIBE {name}").fetchall()}}
                for name in platform.tables
            }
        return sql_tool.run_sql(sql, platform.data_dir, tables) | {"row_limit": sql_tool.ROWS}
    except SqlError as error:
        return {"error": f"{error.code}: {error}"}
