"""Check that every relative link in the repo's Markdown files points to a file that exists.

Usage: python scripts/check_links.py  (exits 1 and lists the broken links)
Only the standard library, so it runs before any dependency is installed.
"""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKIP_DIRS = {".git", ".venv", "data", "node_modules", ".claude"}
LINK = re.compile(r"\[[^\]]*\]\(([^)\s]+)\)")


def markdown_files():
    for path in ROOT.rglob("*.md"):
        if not SKIP_DIRS.intersection(path.relative_to(ROOT).parts):
            yield path


def broken_links(path):
    text = re.sub(r"```.*?```", "", path.read_text(encoding="utf-8"), flags=re.DOTALL)
    for target in LINK.findall(text):
        if re.match(r"^[a-z][a-z0-9+.-]*:", target) or target.startswith("#"):
            continue  # a URL, mailto: or an anchor in the same file
        file_part = target.split("#", 1)[0]
        if file_part and not (path.parent / file_part).exists():
            yield target


def main():
    broken = [
        f"{path.relative_to(ROOT)}: {target}"
        for path in sorted(markdown_files())
        for target in broken_links(path)
    ]
    for line in broken:
        print(f"broken link: {line}")
    return 1 if broken else 0


if __name__ == "__main__":
    sys.exit(main())
