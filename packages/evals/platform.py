"""Connect to the data platform's checkout and the lake it built (ADR-0017). Reads only.

`find(deployment)` returns the checkout a deployment's source.yaml points at, or says what to run.
`Platform.run` runs code against its lake with the checkout's own Python and MetricsService.

    python -m evals.platform <deployment folder>    (`make connect`)
"""

import json
import os
import subprocess
import sys
import warnings
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

# The file `make platform` writes in the `.git` of a clone it makes. It holds the commit whose lake
# is complete, and is empty while a build is unfinished.
MARKER = "made-by-make-platform"

ROOT = Path(__file__).resolve().parents[2]  # this repo, which `path` in source.yaml starts from


class PlatformError(Exception):
    """The platform isn't there, or code run on it failed."""


@dataclass(frozen=True)
class Platform:
    checkout: Path
    commit: str  # the checkout's HEAD, pinned or not
    data_dir: Path  # the folder of the lake
    python: Path  # the checkout's own Python
    tables: tuple[str, ...]  # the only tables Claude may read
    # Tables that only a certified metric reads: the graph knows them, `run_sql` doesn't.
    metric_tables: tuple[str, ...] = field(default=(), kw_only=True)
    # How many days a table may lag behind before the copilot warns. Without an entry, any number.
    stale_after: dict[str, int] = field(default_factory=dict)
    # The table with the results of the platform's own data checks, if it keeps them.
    check_results: str | None = None
    # Kinds of rows that come nearly every day, and changes in what is counted (`copilot.gaps`).
    daily_rows: tuple[dict, ...] = ()
    counting_changes: tuple[dict, ...] = ()

    @property
    def server(self) -> Path:
        """The script of the platform's MCP server."""
        return self.checkout / "packages" / "mcp_server" / "server.py"

    def env(self) -> dict[str, str]:
        """The environment to run the checkout's code in."""
        return {
            **os.environ,
            "PYTHONPATH": str(self.checkout / "packages"),
            "METRICS_DATA_DIR": str(self.data_dir),
            "METRICS_DBT_TARGET": str(self.checkout / "dbt" / "target"),
            "DO_NOT_TRACK": "1",
        }

    def run(self, code: str, *args: str) -> Any:
        """Run `code` in the checkout's Python and return what it assigns to `result`, as JSON.

        `code` finds `service` (a MetricsService on the lake), `MetricQuery` and `sys.argv`.
        """
        script = (
            "import json, sys\n"
            "from metrics_api.service import MetricQuery, MetricsService\n"
            f"service = MetricsService()\n{code}\n"
            "print(json.dumps(result, default=str))\n"
        )
        done = subprocess.run(
            [str(self.python), "-c", script, *args],
            env=self.env(),
            capture_output=True,
            text=True,
            check=False,
        )
        if done.returncode:
            raise PlatformError(done.stderr[-3000:])
        return json.loads(done.stdout)


def find(deployment: Path, checkout: Path | None = None) -> Platform:
    """The platform of `deployment`/source.yaml, in `checkout` or else at its `path`, which
    METRICS_PLATFORM_DIR overrides.
    """
    source = yaml.safe_load((deployment / "source.yaml").read_text())
    named = checkout or os.environ.get("METRICS_PLATFORM_DIR") or ROOT / source["path"]
    checkout = Path(named).resolve()
    data_dir = checkout / source["lake"]
    python = checkout / ".venv" / "bin" / "python"
    target = checkout / "dbt" / "target"
    name = source["repo"].rstrip("/").rsplit("/", 1)[-1].removesuffix(".git")
    marker = checkout / ".git" / MARKER
    if marker.is_file() and not marker.read_text():
        raise PlatformError(
            f"Unfinished build: `make platform` didn't finish building {checkout}. "
            "Run `make platform` again."
        )
    for piece, path in (
        (f"{name} checkout", checkout / ".git"),
        ("checkout's .venv", python),
        ("lake", data_dir / "catalog.sqlite"),
        ("dbt manifest", target / "manifest.json"),
        ("dbt semantic manifest", target / "semantic_manifest.json"),
    ):
        if not path.exists():
            raise PlatformError(
                f"No {piece}: {path} doesn't exist. Run `make install` and `make lake` in "
                f"{name} (METRICS_PLATFORM_DIR=<path> if it is elsewhere), or "
                "`make platform` here and use METRICS_PLATFORM_DIR=data/platform."
            )
    commit = subprocess.run(
        ["git", "-C", str(checkout), "rev-parse", "HEAD"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    if commit != source["commit"]:
        warnings.warn(
            f"{checkout} is at {commit[:7]}, not the pinned {source['commit'][:7]}", stacklevel=2
        )
    return Platform(
        checkout,
        commit,
        data_dir,
        python,
        tuple(source["tables"]),
        source.get("stale_after_days") or {},
        source.get("check_results"),
        tuple(source.get("daily_rows") or ()),
        tuple(source.get("counting_changes") or ()),
        metric_tables=tuple(source.get("metric_tables") or ()),
    )


# The latest day any certified metric has a row for.
LATEST_DAY = """
query = MetricQuery(
    metrics=tuple(m["name"] for m in service.list_metrics()),
    group_by=("metric_time__day",),
    order_by=("-metric_time__day",),
    limit=1,
)
rows = service.run(query).rows
result = rows[0][0][:10] if rows else None
"""


def main(deployment: Path) -> None:
    try:
        platform = find(deployment)
        latest = platform.run(LATEST_DAY)
    except PlatformError as error:
        sys.exit(str(error))
    print(f"checkout    {platform.checkout}")
    print(f"commit      {platform.commit}")
    print(f"lake        {platform.data_dir}")
    print(f"latest day  {latest or 'none: the lake has no rows'}")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
