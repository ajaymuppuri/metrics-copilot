"""What changed in the data platform between the pinned commit and another, in one report
(ADR-0016). It builds nothing itself and changes no tracked file (ADR-0017).

    python -m evals.platform_diff <deployment folder> [--to <commit>]    (`make platform-diff`)

Both commits are checked out and built by scripts/checkout_platform.py, as `make platform` does.
The report is data/platform-diff.md, the body of the weekly pull request. No report: up to date.
Much of it is text from the platform, so all of that is written as code.
"""

import argparse
import json
import os
import re
import subprocess
import sys
import warnings
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from evals import reference, reference_check
from evals.grade import EXPERIMENT_KEYS, same_result, same_values, words
from evals.platform import ROOT, Platform, PlatformError, find
from evals.spec import Eval, EvalError, Kind, Query, load_evals

CHECKOUT_SCRIPT = ROOT / "scripts" / "checkout_platform.py"
BODY_LIMIT = 65_536  # characters GitHub takes in a pull request's body
VALUE_LIMIT = 5000  # characters of one piece of text from the platform
ROWS_SHOWN = 5  # of the rows that only one of two results has


# Every column of the lake, read with the checkout's locked, read-only connection. dbt's manifest
# only lists the columns that are documented.
COLUMNS = """
con = service._connect()
result = con.execute(
    "select concat_ws('.', table_schema, table_name, column_name) "
    "from information_schema.columns where table_catalog = 'lake'"
).fetchall()
con.close()
"""


@dataclass(frozen=True)
class Definitions:
    """What the platform's two dbt manifests and its lake say."""

    metrics: dict[str, dict[str, Any]]  # name: field, dotted, to its value
    names: dict[str, set[str]]  # name: the name, label and synonyms a text may use
    dimensions: set[str]
    teams: set[str]
    columns: set[str]  # of the tables Claude may read
    # Of those tables, their columns and the dimensions, by kind and name. A metric's is a field.
    descriptions: dict[tuple[str, str], str]


def _pruned(value: Any) -> Any:
    """`value` without the nulls and empty values, which a newer dbt may add."""
    if isinstance(value, dict):
        pruned = {key: _pruned(item) for key, item in value.items()}
        return {key: item for key, item in pruned.items() if item not in (None, {}, [])}
    return [_pruned(item) for item in value] if isinstance(value, list) else value


def _fields(value: dict[str, Any], prefix: str = "") -> dict[str, Any]:
    fields = {}
    for key, item in value.items():
        if isinstance(item, dict):
            fields |= _fields(item, f"{prefix}{key}.")
        else:
            fields[prefix + key] = item
    return fields


def lake_columns(platform: Platform) -> set[str]:
    """The columns of the tables Claude may read, directly or through a metric, as
    layer.table.column."""
    columns = {row[0] for row in platform.run(COLUMNS)}
    tables = (*platform.tables, *platform.metric_tables)
    return {column for column in columns if column.rsplit(".", 1)[0] in tables}


def definitions(target: Path, columns: set[str]) -> Definitions:
    """Read the manifests in a checkout's dbt `target` folder, with the lake's `columns`."""
    semantic = json.loads((target / "semantic_manifest.json").read_text())
    manifest = json.loads((target / "manifest.json").read_text())

    measures, dimensions, descriptions = {}, set(), {}
    for model in semantic["semantic_models"]:
        relation = model.get("node_relation") or {}
        date = (model.get("defaults") or {}).get("agg_time_dimension")
        for measure in model.get("measures") or []:
            measures[measure["name"]] = {
                **measure,
                "table": f"{relation.get('schema_name')}.{relation.get('alias')}",
                "agg_time_dimension": measure.get("agg_time_dimension") or date,
            }
        entity = model.get("primary_entity") or next(
            (e["name"] for e in model.get("entities") or [] if e["type"] == "primary"),
            model["name"],
        )
        for dimension in model.get("dimensions") or []:
            name = f"{entity}__{dimension['name']}"
            dimensions.add(name)
            descriptions["dimension", name] = dimension.get("description")

    metrics, names = {}, {}
    for metric in semantic["metrics"]:
        name = metric["name"]
        used = (metric.get("type_params") or {}).get("input_measures") or []
        own = {key: value for key, value in metric.items() if key not in ("name", "metadata")}
        own["measures"] = {m["name"]: measures.get(m["name"], {}) for m in used}
        metrics[name] = _fields(_pruned(own))
        synonyms = metrics[name].get("config.meta.synonyms") or []
        names[name] = {name, metric.get("label") or name, *synonyms}

    teams = {group["name"] for group in (manifest.get("groups") or {}).values()}
    tables = {column.rsplit(".", 1)[0] for column in columns}
    for model in (manifest.get("nodes") or {}).values():
        table = f"{model.get('schema')}.{model.get('alias')}"
        if model["resource_type"] == "model" and table in tables:
            descriptions["table", table] = model.get("description")
            for name, column in model["columns"].items():
                descriptions["column", f"{table}.{name}"] = column.get("description")
    descriptions = {key: text.strip() for key, text in descriptions.items() if text}
    return Definitions(metrics, names, dimensions, teams, columns, descriptions)


def _code(text: str, paths: dict[str, str] | None = None) -> str:
    """Text from the platform as one line of Markdown code, where nothing is Markdown or a
    mention. This machine's paths are replaced, the longest first.
    """
    for path in sorted(paths or {}, key=len, reverse=True):
        text = text.replace(path, paths[path])
    text = " ".join(text.split()) or " "
    if len(text) > VALUE_LIMIT:
        text = text[:VALUE_LIMIT] + "..."
    fence = "`" * (max(map(len, re.findall("`+", text)), default=0) + 1)
    pad = " " if text.startswith("`") or text.endswith("`") else ""
    return f"{fence}{pad}{text}{pad}{fence}"


def _value(fields: dict[Any, Any], field: Any) -> str:
    return _code(json.dumps(fields[field])) if field in fields else "none"


def _section(title: str, lines: list[str]) -> list[str]:
    return [f"## {title}\n\n" + "\n".join(lines)] if lines else []


def describe(old: Definitions, new: Definitions, evals: Sequence[Eval]) -> list[str]:
    """The sections that come from the manifests. Empty ones are left out."""
    added = sorted(new.metrics.keys() - old.metrics.keys())
    removed = sorted(old.metrics.keys() - new.metrics.keys())
    changed = sorted(
        n for n in old.metrics.keys() & new.metrics.keys() if old.metrics[n] != new.metrics[n]
    )

    by_hand = []
    for e in evals:
        if not e.reference or e.reference[0].kind != Kind.RULE:
            continue
        text = f" {words(' '.join([*e.must_say, e.reference[0].rule]))} "
        named = [
            metric
            for metric in sorted({*added, *removed, *changed})
            if any(
                f" {words(name)} " in text
                for name in old.names.get(metric, set()) | new.names.get(metric, set())
            )
        ]
        if named:
            by_hand.append(f"- {_code(e.id)} names {', '.join(map(_code, named))}")

    metrics = [f"- added (no eval yet): {_code(name)}" for name in added]
    metrics += [f"- removed: {_code(name)}" for name in removed]
    for name in changed:
        before, after = old.metrics[name], new.metrics[name]
        metrics.append(f"- changed: {_code(name)}")
        metrics += [
            f"  - {_code(field)}: {_value(before, field)} -> {_value(after, field)}"
            for field in sorted(before.keys() | after.keys())
            if before.get(field) != after.get(field)
        ]

    others = []
    for kind, before, after in (
        ("dimension", old.dimensions, new.dimensions),
        ("team", old.teams, new.teams),
        ("column", old.columns, new.columns),
    ):
        others += [f"- {kind} added: {_code(name)}" for name in sorted(after - before)]
        others += [f"- {kind} removed: {_code(name)}" for name in sorted(before - after)]

    before, after = old.descriptions, new.descriptions
    described = [
        f"- {key[0]} {_code(key[1])}: {_value(before, key)} -> {_value(after, key)}"
        for key in sorted(before.keys() | after.keys())
        if before.get(key) != after.get(key)
    ]

    return [
        *_section("Evals to read again by hand", by_hand),
        *_section("Metrics", metrics),
        *_section("Dimensions, teams and columns", others),
        *_section("Descriptions", described),
    ]


def _records(result: dict[str, Any]) -> list[dict[str, Any]]:
    return [dict(zip(result["columns"], row, strict=True)) for row in result["rows"]]


def _side(result: dict[str, Any], other: dict[str, Any], paths: dict[str, str]) -> str:
    """What one result has that the other doesn't, on one line."""
    if "error" in result:
        return _code(f"failed: {result['error']}", paths)
    if "variants" in result:
        return _code(json.dumps({key: result[key] for key in EXPERIMENT_KEYS}), paths)
    others = [] if "error" in other else _records(other)
    only = []
    for row in _records(result):
        match = next((i for i, o in enumerate(others) if same_values(row, o)), None)
        if match is None:
            only.append(row)
        else:
            del others[match]
    shown = ", ".join(_code(json.dumps(row), paths) for row in only[:ROWS_SHOWN])
    more = f" and {len(only) - ROWS_SHOWN} more" if len(only) > ROWS_SHOWN else ""
    return (shown or "no other rows") + more + f" ({len(result['rows'])} rows)"


def result_sections(
    old: Platform, new: Platform, evals: Sequence[Eval], paths: dict[str, str]
) -> list[str]:
    """The evals whose reference fails on the new lake, and those with a different result."""
    evals = [e for e in evals if e.reference]
    if not evals:
        return []
    failed = reference_check.check(new, evals).failed
    asked: list[tuple[str, Query]] = [
        (e.id, query)
        for e in evals
        if e.id not in failed
        for wanted in e.references
        for query in reference_check.resting_on(wanted)
    ]
    queries = [query for _, query in asked]
    before = reference.run(old, queries)[1]
    after = reference.run(new, queries)[1]
    different = []
    for (id, query), a, b in zip(asked, before, after, strict=True):
        if not same_result(query, a, b):
            what = query.model_dump(mode="json", exclude_defaults=True)
            different += [
                f"- {_code(id)}: {_code(json.dumps(what), paths)}",
                f"  - old: {_side(a, b, paths)}",
                f"  - new: {_side(b, a, paths)}",
            ]
    broken = [f"- {_code(id)}: {_code(why, paths)}" for id, why in failed.items()]
    return [
        *_section("References that no longer work", broken),
        *_section("References with a different result", different),
    ]


def assemble(sections: list[str], link: str) -> str:
    """The report, cut at the end of a line to fit a pull request's body. The link stays."""
    body = "".join(f"{section}\n\n" for section in sections)
    if len(body) + len(link) + 1 > BODY_LIMIT:
        note = f"\n\n_Cut here: GitHub takes {BODY_LIMIT:,} characters in a pull request's body._"
        room = BODY_LIMIT - len(link) - len(note) - 3
        body = body[: body.rfind("\n", 0, room)] + note + "\n\n"
    return f"{body}{link}\n"


def _git(*args: str) -> str:
    return subprocess.run(["git", *args], check=True, capture_output=True, text=True).stdout.strip()


def _build(deployment: Path, checkout: Path, commit: str) -> None:
    subprocess.run(
        [sys.executable, str(CHECKOUT_SCRIPT), str(deployment), str(checkout), commit],
        env={**os.environ, "PYTHONPATH": str(ROOT / "packages")},
        check=True,
    )


def main(deployment: Path, to: str | None = None, data: Path = ROOT / "data") -> None:
    if not deployment.is_dir():
        sys.exit(f"No deployment folder: {deployment}")
    source = yaml.safe_load((deployment / "source.yaml").read_text())
    pinned = source["commit"]
    report = data / "platform-diff.md"
    report.unlink(missing_ok=True)  # so an earlier one isn't taken for this run's
    if to and not re.fullmatch("[0-9a-f]{7,40}", to):
        sys.exit(f"TO={to} isn't a commit hash of 7 to 40 characters")
    try:
        evals = load_evals(deployment)  # before the builds, which take minutes
        if not to:
            found = _git("ls-remote", source["repo"], f"refs/heads/{source['branch']}")
            if not found:
                sys.exit(f"{source['repo']} has no branch {source['branch']}")
            to = found.split()[0]
        if pinned.startswith(to):
            print("Up to date")
            return
        old_checkout, new_checkout = data / "platform", data / "platform-next"
        _build(deployment, old_checkout, pinned)
        if len(to) < 40:  # the first clone knows the full hash
            _git("-C", str(old_checkout), "fetch", "origin")
            to = _git("-C", str(old_checkout), "rev-parse", "--verify", f"{to}^{{commit}}")
            if to == pinned:
                print("Up to date")
                return
        _build(deployment, new_checkout, to)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")  # the new checkout isn't at the pinned commit
            old = find(deployment, old_checkout)
            new = find(deployment, new_checkout)

        paths = {
            str(old.checkout): "<platform>",
            str(new.checkout): "<platform>",
            str(ROOT): "<repo>",
            str(Path.home()): "~",
        }
        adr = _git(
            "-C", str(new.checkout), "diff", "--no-renames", "--name-status",
            "--diff-filter=AM", pinned, to, "--", "docs/adr",
        )  # fmt: skip
        records = [
            f"- {'added' if status == 'A' else 'changed'}: {_code(path)}"
            for status, path in (line.split("\t", 1) for line in adr.splitlines())
        ]
        sections = [
            *result_sections(old, new, evals, paths),
            *describe(
                definitions(old.checkout / "dbt" / "target", lake_columns(old)),
                definitions(new.checkout / "dbt" / "target", lake_columns(new)),
                evals,
            ),
            *_section("Decision records", records),
        ]
    except (EvalError, PlatformError) as error:
        sys.exit(str(error))
    except subprocess.CalledProcessError as error:
        sys.exit(f"{error}\n{error.stderr or ''}")
    url = source["repo"].rstrip("/").removesuffix(".git")
    link = f"[Compare the two commits]({url}/compare/{pinned}...{to})"
    data.mkdir(parents=True, exist_ok=True)
    report.write_text(assemble(sections, link))
    print(f"Wrote {report}: {pinned[:7]} to {to[:7]}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("deployment", type=Path)
    parser.add_argument("--to", default="")
    args = parser.parse_args()
    main(args.deployment, args.to or None)
