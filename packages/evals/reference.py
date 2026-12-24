"""Run reference queries on the connected lake (ADR-0017): the checkout's own MetricsService,
with its own Python, read-only. Grading and the reference check (#54) use it.
"""

import json
from collections.abc import Sequence
from typing import Any

from evals.platform import Platform
from evals.spec import ExperimentQuery, MetricsQuery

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
    platform: Platform, queries: Sequence[MetricsQuery | ExperimentQuery]
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """The platform's metrics, as `list_metrics` gives them, and one result per query.

    A result has the shape the MCP server's tool returns for the same query: `columns`, `rows`
    and `truncated`, or an experiment's `variants` and `comparisons`. A query that failed gives
    `{"error": message}`. All of it is one call into the checkout.
    """
    result = platform.run(RUN, json.dumps([query.model_dump(mode="json") for query in queries]))
    return result["metrics"], result["results"]
