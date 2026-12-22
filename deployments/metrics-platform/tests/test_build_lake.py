"""When build_lake.py builds, checked on a stand-in checkout whose `make lake` only counts."""

import importlib.util
import subprocess
import sys
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location(
    "build_lake", Path(__file__).resolve().parents[1] / "build_lake.py"
)
build_lake = importlib.util.module_from_spec(spec)
spec.loader.exec_module(build_lake)

# The stand-in `make lake`: counts the build and writes the semantic manifest, as dbt does.
MAKE_LAKE = (
    "lake:\n\t@echo built >> ../builds\n"
    "\t@mkdir -p dbt/target && touch dbt/target/semantic_manifest.json\n"
)


def commit(checkout: Path, makefile: str) -> None:
    (checkout / "Makefile").write_text(makefile)
    git = ["git", "-C", str(checkout), "-c", "user.name=t", "-c", "user.email=t@example.invalid"]
    subprocess.run([*git, "add", "-A"], check=True)
    subprocess.run([*git, "commit", "-qm", "c", "--no-gpg-sign"], check=True)


@pytest.fixture
def checkout(tmp_path):
    path = tmp_path / "checkout"
    for table in ("exposures", "conversions"):
        folder = path / "tests" / "fixtures" / "experiments" / table
        folder.mkdir(parents=True)
        (folder / "batch-0001.csv").write_text("event_id\n")
    (path / "packages" / "generator").mkdir(parents=True)
    (path / "packages" / "generator" / "landing.py").write_text("")
    (path / ".venv" / "bin").mkdir(parents=True)
    (path / ".venv" / "bin" / "python").symlink_to(sys.executable)
    subprocess.run(["git", "init", "-q", str(path)], check=True)
    commit(path, MAKE_LAKE)
    return path


def test_builds_only_when_something_it_needs_changed_or_forced(checkout, tmp_path):
    lake = tmp_path / "lake"

    def builds(**kwargs):
        build_lake.build(checkout, lake, **kwargs)
        return len((tmp_path / "builds").read_text().splitlines())

    assert builds() == 1
    assert builds() == 1
    assert builds(force=True) == 2
    commit(checkout, MAKE_LAKE + "# changed\n")
    assert builds() == 3
    # A checkout cloned again, or reset, at the same commit.
    (checkout / "dbt" / "target" / "semantic_manifest.json").unlink()
    assert builds() == 4
    assert (lake / "landing" / "exposures" / "batch-0001.csv").exists()


def test_a_failed_build_never_looks_finished(checkout, tmp_path):
    lake = tmp_path / "lake"
    build_lake.build(checkout, lake)
    commit(checkout, "lake:\n\t@false\n")
    with pytest.raises(subprocess.CalledProcessError):
        build_lake.build(checkout, lake)
    assert not (lake / build_lake.STAMP).exists()


def test_an_interrupted_delete_never_looks_finished(checkout, tmp_path, monkeypatch):
    lake = tmp_path / "lake"
    build_lake.build(checkout, lake)

    def interrupted(*args, **kwargs):
        raise KeyboardInterrupt

    monkeypatch.setattr(build_lake.shutil, "rmtree", interrupted)
    with pytest.raises(KeyboardInterrupt):
        build_lake.build(checkout, lake, force=True)
    assert not (lake / build_lake.STAMP).exists()
