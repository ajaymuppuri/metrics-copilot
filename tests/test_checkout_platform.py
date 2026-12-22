import importlib.util
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "checkout_platform.py"
spec = importlib.util.spec_from_file_location("checkout_platform", SCRIPT)
checkout_platform = importlib.util.module_from_spec(spec)
spec.loader.exec_module(checkout_platform)

# A stand-in platform with only `install` and `lake`. Each logs its name and make arguments.
MAKEFILE = """install lake:
	@echo "$@ $(MAKEOVERRIDES)" >> ../runs
	@mkdir -p .venv/bin data dbt/target && touch .venv/bin/python
	@[ $@ = install ] || touch data/catalog.sqlite dbt/target/manifest.json \\
		dbt/target/semantic_manifest.json
"""
ONE_BUILD = ["install CLICKHOUSE=0", "lake CLICKHOUSE=0"]


@pytest.fixture
def stand_in(tmp_path):
    repo = tmp_path / "repo"
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    git = ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.invalid"]

    class StandIn:
        checkout = tmp_path / "checkout"

        def commit(self, makefile):
            (repo / "Makefile").write_text(makefile)
            subprocess.run([*git, "add", "-A"], check=True)
            subprocess.run([*git, "commit", "-qm", "c", "--no-gpg-sign"], check=True)
            head = subprocess.run(
                [*git, "rev-parse", "HEAD"], check=True, capture_output=True, text=True
            )
            return head.stdout.strip()

        def platform(self, commit):
            """Run the script and return the make targets run so far."""
            (tmp_path / "source.yaml").write_text(f"repo: {repo}\ncommit: {commit}\nlake: data\n")
            checkout_platform.main(tmp_path, self.checkout)
            return (tmp_path / "runs").read_text().splitlines()

    return StandIn()


def test_runs_install_and_lake_once_for_each_pinned_commit(stand_in):
    first = stand_in.commit(MAKEFILE)
    assert stand_in.platform(first) == ONE_BUILD
    assert stand_in.platform(first) == ONE_BUILD
    # A lake deleted since (metrics-platform's `make lake-reset`) is built again.
    (stand_in.checkout / "data" / "catalog.sqlite").unlink()
    assert stand_in.platform(first) == ONE_BUILD * 2
    # A commit made after the clone is fetched, checked out and built.
    second = stand_in.commit(MAKEFILE + "# changed\n")
    assert stand_in.platform(second) == ONE_BUILD * 3


def test_a_failed_build_is_not_taken_for_a_finished_one(stand_in):
    failing = stand_in.commit(MAKEFILE + "\t@touch data/half-built; [ $@ = install ]\n")
    stamp = stand_in.checkout / "data" / "built-from"
    for _ in range(2):
        with pytest.raises(subprocess.CalledProcessError):
            stand_in.platform(failing)
        assert not stamp.exists()
    # The next build starts without the failed one's files.
    assert stand_in.platform(stand_in.commit(MAKEFILE))[-2:] == ONE_BUILD
    assert not (stand_in.checkout / "data" / "half-built").exists()


def test_an_interrupted_delete_is_not_taken_for_a_finished_build(stand_in, monkeypatch):
    first = stand_in.commit(MAKEFILE)
    stand_in.platform(first)
    (stand_in.checkout / "data" / "catalog.sqlite").unlink()

    def interrupted(*args, **kwargs):
        raise KeyboardInterrupt

    monkeypatch.setattr(checkout_platform.shutil, "rmtree", interrupted)
    with pytest.raises(KeyboardInterrupt):
        stand_in.platform(first)
    assert not (stand_in.checkout / "data" / "built-from").exists()
