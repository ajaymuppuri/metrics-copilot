import os
import shutil
import subprocess
import sys
from pathlib import Path

CHECK_LINKS = Path(__file__).resolve().parent.parent / "scripts" / "check_links.py"


def test_check_links_exits_1_on_a_broken_relative_link(tmp_path):
    # The script checks the repo it sits in, so give it a small repo of its own.
    script = tmp_path / "scripts" / "check_links.py"
    script.parent.mkdir()
    shutil.copy(CHECK_LINKS, script)
    (tmp_path / "other.md").write_text("Another page.\n")
    readme = tmp_path / "README.md"

    def run():
        return subprocess.run([sys.executable, script], check=False, capture_output=True, text=True)

    readme.write_text("[good](other.md)\n")
    assert run().returncode == 0

    readme.write_text("[good](other.md) [bad](missing.md)\n")
    result = run()
    assert result.returncode == 1
    assert result.stdout == "broken link: README.md: missing.md\n"


def test_no_file_in_packages_names_the_deployments_folder():
    # The deployment folder always comes in as a parameter (ADR-0016).
    packages = Path(__file__).resolve().parent.parent / "packages"
    named = [
        str(path.relative_to(packages))
        for path in packages.rglob("*")
        if path.is_file()
        and "__pycache__" not in path.parts
        and b"deployments/" in path.read_bytes()
    ]
    assert named == []


def test_make_ask_passes_a_dollar_sign_on_unchanged():
    question = 'Who paid over $500 in "Nov", and what is $(shell echo this)?'
    root = Path(__file__).resolve().parent.parent
    # `echo` stands in for uv, so the recipe prints what it would run.
    command = ["make", "--no-print-directory", "ask", "UV=echo"]
    for args, env in (([f"Q={question}"], {}), ([], {"Q": question})):
        result = subprocess.run(
            command + args,
            cwd=root,
            env=os.environ | env,
            check=True,
            capture_output=True,
            text=True,
        )
        assert result.stdout.endswith(f" {question}\n")
