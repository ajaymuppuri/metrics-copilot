import importlib.util
import os
import subprocess
import time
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

        def platform(self, commit, extra=""):
            """Run the script and return the make targets run so far."""
            source = f"repo: {repo}\ncommit: {commit}\nlake: data\n{extra}"
            (tmp_path / "source.yaml").write_text(source)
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


def test_a_lake_built_without_the_lake_vars_is_built_again(stand_in):
    commit = stand_in.commit(MAKEFILE)
    assert stand_in.platform(commit) == ONE_BUILD
    with_vars = "lake_vars: {SAMPLE: yes-please}\n"
    # On make's command line, where a variable set later is listed first.
    again = [f"{target} SAMPLE=yes-please CLICKHOUSE=0" for target in ("install", "lake")]
    assert stand_in.platform(commit, with_vars) == ONE_BUILD + again
    assert stand_in.platform(commit, with_vars) == ONE_BUILD + again
    assert stand_in.platform(commit) == ONE_BUILD + again + ONE_BUILD


def test_a_number_in_lake_vars_is_passed_on(stand_in):
    commit = stand_in.commit(MAKEFILE)
    runs = stand_in.platform(commit, "lake_vars: {ACCOUNTS: 50}\n")
    assert runs == [f"{target} ACCOUNTS=50 CLICKHOUSE=0" for target in ("install", "lake")]


def test_a_failed_build_is_not_taken_for_a_finished_one(stand_in):
    failing = stand_in.commit(MAKEFILE + "\t@touch data/half-built; [ $@ = install ]\n")
    marker = stand_in.checkout / ".git" / checkout_platform.MARKER
    for _ in range(2):
        with pytest.raises(subprocess.CalledProcessError):
            stand_in.platform(failing)
        assert marker.read_text() == ""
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
    assert (stand_in.checkout / ".git" / checkout_platform.MARKER).read_text() == ""


@pytest.mark.parametrize("linked", [False, True], ids=["no marker", "symlink"])
def test_a_checkout_it_did_not_make_is_left_as_it_is(stand_in, tmp_path, linked):
    commit = stand_in.commit(MAKEFILE)
    theirs = tmp_path / "theirs" if linked else stand_in.checkout
    subprocess.run(["git", "clone", "-q", str(tmp_path / "repo"), str(theirs)], check=True)
    if linked:
        # Even a clone with the marker is left alone behind a symlink.
        (theirs / ".git" / checkout_platform.MARKER).touch()
        stand_in.checkout.symlink_to(theirs)
    (theirs / "data").mkdir()
    (theirs / "data" / "catalog.sqlite").write_text("theirs")

    def contents():
        return {p: p.read_bytes() for p in theirs.rglob("*") if p.is_file()}

    before = contents()
    with pytest.raises(SystemExit, match="isn't a clone that `make platform` made"):
        stand_in.platform(commit)
    assert contents() == before
    assert not (tmp_path / "runs").exists()


def test_a_failed_clone_leaves_nothing_behind(stand_in, tmp_path):
    commit = stand_in.commit(MAKEFILE)
    (tmp_path / "repo").rename(tmp_path / "gone")
    before = sorted(tmp_path.iterdir())
    with pytest.raises(subprocess.CalledProcessError):
        stand_in.platform(commit)
    assert sorted(tmp_path.iterdir()) == sorted([*before, tmp_path / "source.yaml"])


def test_a_given_commit_is_built_with_a_lake_from_today(stand_in, tmp_path):
    """`make platform-diff` compares two lakes, so both have to be from the same day."""
    first = stand_in.commit(MAKEFILE)
    second = stand_in.commit(MAKEFILE + "# changed\n")
    stand_in.platform(first)
    catalog = stand_in.checkout / "data" / "catalog.sqlite"
    yesterday = time.time() - 24 * 60 * 60
    os.utime(catalog, (yesterday, yesterday))
    # `make platform` keeps an older lake of the pinned commit.
    assert stand_in.platform(first) == ONE_BUILD

    def given(commit):
        checkout_platform.main(tmp_path, stand_in.checkout, commit)
        return (tmp_path / "runs").read_text().splitlines()

    assert given(first) == ONE_BUILD * 2
    assert given(first) == ONE_BUILD * 2
    assert given(second) == ONE_BUILD * 3
