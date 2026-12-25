"""Check out a deployment's data platform at its pinned commit and build its lake there.

    python scripts/checkout_platform.py <deployment folder> <checkout folder> [<commit>]

`repo` and `commit` come from the deployment's source.yaml. Run through `make platform`. It runs
the platform's own `make install` and `make lake`, and does nothing if that commit's lake is
already there.
With a commit (`make platform-diff`), that one is built instead of the pinned one, and a lake
from an earlier day is built again: the platform generates its history up to today, so two lakes
compare only when built on the same day.

The script changes only a clone it made itself, which it knows by the marker in its `.git`
(evals.platform.MARKER). Anything else at the checkout's path, a symlink too, stops it with nothing
changed. In its own clone it deletes the lake before a build, because `make lake` would keep a
half-generated history from an interrupted run.
"""

import datetime as dt
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import yaml
from evals.platform import MARKER

# Time limits, in seconds: the platform's install downloads its packages, its lake takes minutes.
GIT_TIMEOUT = 600
MAKE_TIMEOUT = 1800


def git(checkout: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(checkout), *args],
        check=True,
        capture_output=True,
        text=True,
        timeout=GIT_TIMEOUT,
    ).stdout.strip()


def _built_today(catalog: Path) -> bool:
    return dt.date.fromtimestamp(catalog.stat().st_mtime) == dt.date.today()


def main(deployment: Path, checkout: Path, commit: str | None = None) -> None:
    source = yaml.safe_load((deployment / "source.yaml").read_text())
    same_day = commit is not None
    commit = commit or source["commit"]
    # The commit whose lake is complete: emptied before anything it vouches for, written last.
    marker = checkout / ".git" / MARKER
    if not checkout.exists() and not checkout.is_symlink():
        # Renamed into place once marked, so an interrupted clone is never left at `checkout`.
        checkout.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=checkout.parent) as temporary:
            clone = Path(temporary) / "clone"
            subprocess.run(
                ["git", "clone", source["repo"], str(clone)], check=True, timeout=GIT_TIMEOUT
            )
            (clone / ".git" / MARKER).touch()
            clone.rename(checkout)
    if checkout.is_symlink() or not marker.is_file():
        sys.exit(
            f"{checkout} isn't a clone that `make platform` made, so it is left as it is. "
            "Move it away and run `make platform` again, or connect to it with "
            f"METRICS_PLATFORM_DIR={checkout}."
        )
    data = checkout / source["lake"]
    needed = (
        checkout / ".venv" / "bin" / "python",  # False for a restored .venv without its Python
        data / "catalog.sqlite",
        checkout / "dbt" / "target" / "manifest.json",
        checkout / "dbt" / "target" / "semantic_manifest.json",
    )
    if (
        git(checkout, "rev-parse", "HEAD") == commit
        and marker.read_text() == commit
        and all(path.exists() for path in needed)
        and (not same_day or _built_today(data / "catalog.sqlite"))
    ):
        print(f"{checkout} already has the lake of {commit[:7]}")
        return
    marker.write_text("")
    if data.exists():
        shutil.rmtree(data)
    try:
        git(checkout, "cat-file", "-e", f"{commit}^{{commit}}")
    except subprocess.CalledProcessError:
        git(checkout, "fetch", "origin")
    git(checkout, "checkout", "--detach", commit)
    # Our own make and virtualenv settings must not leak into the platform's.
    ours = ("MAKEFLAGS", "MFLAGS", "MAKEOVERRIDES", "VIRTUAL_ENV")
    env = {k: v for k, v in os.environ.items() if k not in ours}
    for target in ("install", "lake"):
        # CLICKHOUSE=0: an optional copy of the data that nothing here reads.
        subprocess.run(
            ["make", "-C", str(checkout), target, "CLICKHOUSE=0"],
            env=env,
            check=True,
            timeout=MAKE_TIMEOUT,
        )
    marker.write_text(commit)
    print(f"Built the lake of {commit[:7]} in {data}")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]), *sys.argv[3:4])
