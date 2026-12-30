"""What Ajay's own questions used: the status line that shows it, and `make usage` (ADR-0039).

python usage.py status <file>        Claude Code's status line: its input comes on stdin
python usage.py summary <file>       the medians of data/usage.jsonl per day and setup
"""

import json
import statistics
import sys
from collections import defaultdict
from pathlib import Path

WINDOWS = {"five_hour": "5-hour limit", "seven_day": "weekly limit"}
COLUMNS = ("day", "setup", "questions", "cost (USD)", "cost each", "tokens", "seconds")
COLUMNS += ("tool calls", "sent back")


def status(event: dict, file: Path) -> str:
    """One line for the user. The plan's percentages also go to `file`, for the log."""
    limits = event.get("rate_limits") or {}
    used = {name: (limits.get(name) or {}).get("used_percentage") for name in WINDOWS}
    file.write_text(json.dumps(used), encoding="utf-8")
    said = [f"{WINDOWS[name]} {value:.0f}%" for name, value in used.items() if value is not None]
    cost = (event.get("cost") or {}).get("total_cost_usd")
    if cost is not None:
        said.append(f"this chat ${cost:.2f} at API prices, not billed")
    return " | ".join(said)


def summary(lines: list[dict]) -> str:
    """Per local day and setup: the sum of the cost, and the medians per question."""
    groups = defaultdict(list)
    for line in lines:
        groups[line["day"], line["setup"]].append(line)

    def median(found: list[dict], name: str, form: str) -> str:
        return format(statistics.median(line[name] for line in found), form)

    rows = [COLUMNS]
    for (day, setup), found in sorted(groups.items()):
        rows.append(
            (
                day,
                setup,
                str(len(found)),
                f"{sum(line['cost_usd'] for line in found):.2f}",
                median(found, "cost_usd", ".4f"),
                format(statistics.median(sum(line["tokens"].values()) for line in found), ".0f"),
                median(found, "seconds", ".1f"),
                median(found, "tool_calls", "g"),
                str(sum(line["sent_back"] for line in found)),
            )
        )
    widths = [max(map(len, column)) for column in zip(*rows, strict=True)]
    table = ["  ".join(map(str.ljust, row, widths)).rstrip() for row in rows]
    note = "Medians per question, but for the sums of the cost and of the answers sent back."
    return "\n".join(
        [*table, "", f"{note} The cost is at API prices: your plan isn't billed for it."]
    )


def main(what: str, file: Path) -> None:
    if what == "status":
        print(status(json.load(sys.stdin), file))
    elif not file.exists():
        sys.exit(f"No questions yet: {file} doesn't exist. `make chat` writes it.")
    else:
        print(summary([json.loads(line) for line in file.read_text("utf-8").splitlines()]))


if __name__ == "__main__":
    main(sys.argv[1], Path(sys.argv[2]))
