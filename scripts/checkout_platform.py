"""Check out a deployment's data platform at its pinned commit and build its lake there.

    python scripts/checkout_platform.py <deployment folder> <checkout folder>

`repo` and `commit` come from the deployment's source.yaml. Run through `make platform`. It runs
the platform's own `make install` and `make lake`, and does nothing if that commit's lake is
already there. The checkout is our own copy: its lake is deleted before a build, because
`make lake` would keep a half-generated history from an interrupted run.
"""

import os
import shutil
import subprocess
import sys
from pathlib import Path

import yaml


def git(checkout: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(checkout), *args], check=True, capture_output=True, text=True
    ).stdout.strip()


def main(deployment: Path, checkout: Path) -> None:
    source = yaml.safe_load((deployment / "source.yaml").read_text())
    commit = source["commit"]
    if not (checkout / ".git").exists():
        subprocess.run(["git", "clone", source["repo"], str(checkout)], check=True)
    data = checkout / source["lake"]
    # The commit whose lake is complete: deleted before anything it vouches for, written last.
    stamp = data / "built-from"
    needed = (
        checkout / ".venv" / "bin" / "python",  # False for a restored .venv without its Python
        data / "catalog.sqlite",
        checkout / "dbt" / "target" / "manifest.json",
        checkout / "dbt" / "target" / "semantic_manifest.json",
    )
    if (
        git(checkout, "rev-parse", "HEAD") == commit
        and stamp.exists()
        and stamp.read_text() == commit
        and all(path.exists() for path in needed)
    ):
        print(f"{checkout} already has the lake of {commit[:7]}")
        return
    stamp.unlink(missing_ok=True)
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
        subprocess.run(["make", "-C", str(checkout), target, "CLICKHOUSE=0"], env=env, check=True)
    stamp.write_text(commit)
    print(f"Built the lake of {commit[:7]} in {data}")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
