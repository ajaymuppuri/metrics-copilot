import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "checkout_platform.py"


def test_installs_once_for_each_pinned_commit(tmp_path):
    repo = tmp_path / "repo"
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    git = ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.invalid"]

    def commit(comment):
        (repo / "Makefile").write_text(
            "install:\n\t@mkdir -p .venv/bin && touch .venv/bin/python\n"
            f"\t@echo installed >> ../installs\n# {comment}\n"
        )
        subprocess.run([*git, "add", "-A"], check=True)
        subprocess.run([*git, "commit", "-qm", comment, "--no-gpg-sign"], check=True)
        head = subprocess.run(
            [*git, "rev-parse", "HEAD"], check=True, capture_output=True, text=True
        )
        return head.stdout.strip()

    def installs(pinned):
        (tmp_path / "source.yaml").write_text(f"repo: {repo}\ncommit: {pinned}\n")
        subprocess.run([sys.executable, SCRIPT, tmp_path, tmp_path / "checkout"], check=True)
        return len((tmp_path / "installs").read_text().splitlines())

    first = commit("first")
    assert installs(first) == 1
    assert installs(first) == 1
    # A commit made after the clone is fetched, checked out and installed.
    second = commit("second")
    assert installs(second) == 2
