"""Build the eval lake from metrics-platform's two hand-worked test fixtures (ADR-0017).

    python build_lake.py <metrics-platform checkout> <lake folder> [--force]

Run through `make eval-lake`. The checkout must be installed. Does nothing if the lake was
already built from the checkout's commit and the checkout still has the semantic manifest that
queries read. The lake is rebuilt in place, because DuckLake's catalog stores absolute paths.
The commit is deleted before the old lake and written after the new one, so a failed or
interrupted build never looks finished. Nothing in the checkout's tracked files changes.
"""

import argparse
import os
import shutil
import subprocess
from pathlib import Path

STAMP = "built-from"  # in the lake folder: the commit the lake was built from


def build(checkout: Path, lake: Path, force: bool = False) -> None:
    checkout, lake = checkout.resolve(), lake.resolve()
    commit = subprocess.run(
        ["git", "-C", str(checkout), "rev-parse", "HEAD"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    stamp = lake / STAMP
    # Written by `make lake` into the checkout, not the lake, and needed to query the lake.
    manifest = checkout / "dbt" / "target" / "semantic_manifest.json"
    if not force and stamp.exists() and stamp.read_text() == commit and manifest.exists():
        print(f"{lake} is already built from {commit[:7]}")
        return

    stamp.unlink(missing_ok=True)
    if lake.exists():
        shutil.rmtree(lake)
    landing = lake / "landing"
    # The experiment files go first: `landing.py fixture` then adds no header-only file for a
    # day that has one, so each experiment day's rows come from the experiment fixture alone.
    for table in ("exposures", "conversions"):
        shutil.copytree(checkout / "tests" / "fixtures" / "experiments" / table, landing / table)

    # Our own make and virtualenv settings must not leak into the checkout's.
    env = {
        k: v
        for k, v in os.environ.items()
        if k not in ("MAKEFLAGS", "MFLAGS", "MAKEOVERRIDES", "VIRTUAL_ENV")
    }
    env["METRICS_DATA_DIR"] = str(lake)
    subprocess.run(
        [str(checkout / ".venv" / "bin" / "python"), "packages/generator/landing.py", "fixture"],
        cwd=checkout,
        env=env,
        check=True,
    )
    # `make lake` refuses while the checkout's Dagster or API answers, to protect the
    # checkout's own lake. This lake is a different folder, so point the check at port 0.
    subprocess.run(
        ["make", "-C", str(checkout), "lake", f"DATA={lake}", "CLICKHOUSE=0"]
        + ["DAGSTER_PORT=0", "API_PORT=0"],
        env=env,
        check=True,
    )
    stamp.write_text(commit)
    print(f"Built {lake} from {commit[:7]}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkout", type=Path)
    parser.add_argument("lake", type=Path)
    parser.add_argument("--force", action="store_true", help="rebuild even if nothing changed")
    args = parser.parse_args()
    build(args.checkout, args.lake, args.force)
