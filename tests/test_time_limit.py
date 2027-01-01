"""The time limits of conftest.py, in a test run of their own."""

import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
TESTS = """
import time
import pytest

@pytest.fixture(scope="module")
def setup():
    time.sleep(0.3)

@pytest.mark.slow(seconds=0.2, why="a test")
def test_slow_setup(setup):
    pass

@pytest.mark.slow(seconds=0.2, why="a test")
def test_after_the_setup(setup):
    pass

@pytest.mark.slow(seconds=5, why="a test")
def test_allowed(setup):
    time.sleep(0.3)

@pytest.mark.slow(seconds=5, why=" ")
def test_no_reason():
    pass

@pytest.mark.slow(seconds="5", why="a test")
def test_no_number():
    pass

def test_folder():
    time.sleep(0.3)

def test_quick():
    pass
"""


@pytest.mark.parametrize("ci", ["true", ""])
def test_a_test_that_takes_too_long_fails_in_ci_and_is_named_elsewhere(tmp_path, ci):
    conftest = (ROOT / "conftest.py").read_text()
    (tmp_path / "conftest.py").write_text(re.sub(r'"tests": \d+', '"tests": 0.2', conftest))
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_some.py").write_text(TESTS)
    command = [sys.executable, "-m", "pytest", "-q", "-rA", "--rootdir", str(tmp_path), "-p"]
    done = subprocess.run(
        [*command, "no:cacheprovider", "tests"],
        cwd=tmp_path,
        env=os.environ | {"CI": ci},
        capture_output=True,
        text=True,
        check=False,
    )
    passed = set(re.findall(r"^PASSED \S+::(\w+)", done.stdout, re.MULTILINE))
    slow = {"test_slow_setup", "test_folder"}
    quick = {"test_after_the_setup", "test_allowed", "test_quick"}
    assert passed == (quick if ci else quick | slow), done.stdout
    named = re.findall(r"::(\w+) passed but took \d\.\d s, and may take 0\.2", done.stdout)
    assert set(named) == slow
    assert ("TOO SLOW" in done.stdout) == (not ci)
    # Errors anywhere, of their own test only.
    assert "say why" in done.stdout and "is a number" in done.stdout
