"""Clone a deployment's data platform at its pinned commit, and install it.

    python scripts/checkout_platform.py <deployment folder> <checkout folder>

`repo` and `commit` come from the deployment's source.yaml. Run through `make platform`. A
checkout that is already installed at that commit is left alone.
"""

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
    # Written after a successful install. Inside .venv, so deleting the .venv reinstalls.
    stamp = checkout / ".venv" / "installed-commit"
    python = checkout / ".venv" / "bin" / "python"
    if (
        git(checkout, "rev-parse", "HEAD") == commit
        and stamp.exists()
        and stamp.read_text() == commit
        and python.exists()  # False for a restored .venv whose interpreter is gone
    ):
        return
    stamp.unlink(missing_ok=True)
    try:
        git(checkout, "cat-file", "-e", f"{commit}^{{commit}}")
    except subprocess.CalledProcessError:
        git(checkout, "fetch", "origin")
    git(checkout, "checkout", "--detach", commit)
    subprocess.run(["make", "-C", str(checkout), "install", "CLICKHOUSE=0"], check=True)
    stamp.write_text(commit)


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
