import subprocess
import warnings

import pytest

from evals import platform

PIECES = {
    "shop-data checkout": ".git",
    "checkout's .venv": ".venv/bin/python",
    "lake": "data/catalog.sqlite",
    "dbt manifest": "dbt/target/manifest.json",
    "dbt semantic manifest": "dbt/target/semantic_manifest.json",
}


def checkout_with_everything(path):
    subprocess.run(["git", "init", "-q", str(path)], check=True)
    git = ["git", "-C", str(path), "-c", "user.name=t", "-c", "user.email=t@example.invalid"]
    subprocess.run([*git, "commit", "-qm", "c", "--allow-empty", "--no-gpg-sign"], check=True)
    for piece in list(PIECES.values())[1:]:
        (path / piece).parent.mkdir(parents=True, exist_ok=True)
        (path / piece).touch()
    head = subprocess.run([*git, "rev-parse", "HEAD"], check=True, capture_output=True, text=True)
    return head.stdout.strip()


def deployment(folder, commit, path="checkout"):
    (folder / "source.yaml").write_text(
        "repo: https://example.invalid/acme/shop-data.git\n"
        f"commit: {commit}\npath: {path}\nlake: data\ntables: [core.a]\n"
    )
    return folder


@pytest.fixture(autouse=True)
def repo_root(tmp_path, monkeypatch):
    monkeypatch.setattr(platform, "ROOT", tmp_path)
    monkeypatch.delenv("METRICS_PLATFORM_DIR", raising=False)


def test_finds_the_checkout_from_the_repo_root(tmp_path):
    commit = checkout_with_everything(tmp_path / "checkout")
    with warnings.catch_warnings():
        warnings.simplefilter("error")  # the pinned commit: no warning
        found = platform.find(deployment(tmp_path, commit))
    assert found.checkout == (tmp_path / "checkout").resolve()
    assert found.data_dir == found.checkout / "data"
    assert found.python == found.checkout / ".venv" / "bin" / "python"
    assert (found.commit, found.tables) == (commit, ("core.a",))


@pytest.mark.parametrize("piece", PIECES)
def test_each_missing_piece_says_what_to_run(tmp_path, piece):
    commit = checkout_with_everything(tmp_path / "checkout")
    missing = tmp_path / "checkout" / PIECES[piece]
    if missing.name == ".git":
        missing.rename(tmp_path / "moved")
    else:
        missing.unlink()
    with pytest.raises(platform.PlatformError) as error:
        platform.find(deployment(tmp_path, commit))
    message = str(error.value)
    assert message.startswith(f"No {piece}: ")
    assert "`make install` and `make lake`" in message
    assert "`make platform`" in message


def test_an_unfinished_build_is_refused(tmp_path):
    commit = checkout_with_everything(tmp_path / "checkout")
    marker = tmp_path / "checkout" / ".git" / platform.MARKER
    marker.touch()
    with pytest.raises(platform.PlatformError, match="Run `make platform` again"):
        platform.find(deployment(tmp_path, commit))
    marker.write_text(commit)
    assert platform.find(deployment(tmp_path, commit)).commit == commit


def test_the_environment_variable_wins_over_the_path(tmp_path, monkeypatch):
    checkout_with_everything(tmp_path / "checkout")
    commit = checkout_with_everything(tmp_path / "other")
    monkeypatch.setenv("METRICS_PLATFORM_DIR", str(tmp_path / "other"))
    assert platform.find(deployment(tmp_path, commit)).checkout == (tmp_path / "other").resolve()


def test_another_commit_warns_and_goes_on(tmp_path):
    commit = checkout_with_everything(tmp_path / "checkout")
    with pytest.warns(UserWarning, match="not the pinned 0000000"):
        found = platform.find(deployment(tmp_path, "0" * 39 + "a"))
    assert found.commit == commit
