"""`make platform-diff` on made-up manifests, hand-written results and a stand-in platform."""

import copy
import json
import subprocess
from pathlib import Path

import pytest
from evals.spec import Eval

from evals import platform_diff, reference

SEMANTIC = {
    "semantic_models": [
        {
            "name": "sales",
            "primary_entity": "sale",
            "node_relation": {"schema_name": "core", "alias": "sales"},
            "defaults": {"agg_time_dimension": "day"},
            "measures": [
                {"name": "amount", "agg": "sum", "expr": None},
                {"name": "orders", "agg": "sum", "expr": None},
            ],
            "dimensions": [{"name": "country"}],
        }
    ],
    "metrics": [
        {
            "name": name,
            "label": name.title(),
            "description": f"The {name}.",
            "type_params": {"measure": {"name": measure}, "input_measures": [{"name": measure}]},
            "config": {"meta": {"owner": "ann", "synonyms": [f"total {name}"]}},
            "metadata": None,
        }
        for name, measure in (("takings", "amount"), ("order_count", "orders"))
    ],
}
MANIFEST = {"groups": {"group.x.shop": {"name": "shop"}}}
COLUMNS = {"core.sales.day", "core.sales.amount"}


def definitions(folder: Path, semantic=SEMANTIC, manifest=MANIFEST, columns=COLUMNS):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "semantic_manifest.json").write_text(json.dumps(semantic))
    (folder / "manifest.json").write_text(json.dumps(manifest))
    return platform_diff.definitions(folder, columns)


def an_eval(id, reference, behaviour="answer", **fields):
    return Eval(
        id=id,
        question="?",
        category="metric",
        behaviour=behaviour,
        reference=reference,
        why="Because.",
        status="draft",
        **fields,
    )


RULES = [
    an_eval("by-label", {"rule": "Says how Takings are dated."}, must_say=["the day of sale"]),
    an_eval("by-synonym", {"rule": "dating"}, must_say=["total order_count counts days"]),
    an_eval("another", {"rule": "dating"}, must_say=["mistakings are not takingsx"]),
    an_eval("a-query", {"metrics": ["takings"]}, must_say=["takings"]),
]


def test_equal_manifests_give_an_empty_report(tmp_path):
    old = definitions(tmp_path / "old")
    assert platform_diff.describe(old, definitions(tmp_path / "new"), RULES) == []


def test_metrics_added_removed_and_changed(tmp_path):
    new = copy.deepcopy(SEMANTIC)
    new["semantic_models"][0]["measures"][0]["expr"] = "amount - tax"  # takings' measure
    del new["metrics"][1]  # order_count
    new["metrics"].append({"name": "refunded", "type_params": {}})

    report = "\n".join(
        platform_diff.describe(
            definitions(tmp_path / "old"), definitions(tmp_path / "new", new), RULES
        )
    )

    assert "- added (no eval yet): `refunded`" in report
    assert "- removed: `order_count`" in report
    assert "- changed: `takings`" in report
    assert '  - `measures.amount.expr`: none -> `"amount - tax"`' in report
    # The rule evals that name a changed metric by its label or a synonym, and only those.
    assert "- `by-label` names `takings`" in report
    assert "- `by-synonym` names `order_count`" in report
    assert "another" not in report
    assert "a-query" not in report
    assert report.index("Evals to read again") < report.index("## Metrics")


def test_a_measures_table_and_date(tmp_path):
    new = copy.deepcopy(SEMANTIC)
    model = new["semantic_models"][0]
    model["node_relation"]["alias"] = "orders"
    model["defaults"]["agg_time_dimension"] = "paid"  # takings' measure has no date of its own
    model["measures"][1]["agg_time_dimension"] = "shipped"

    report = "\n".join(
        platform_diff.describe(
            definitions(tmp_path / "old"), definitions(tmp_path / "new", new), []
        )
    )

    for line in (
        '`measures.amount.table`: `"core.sales"` -> `"core.orders"`',
        '`measures.amount.agg_time_dimension`: `"day"` -> `"paid"`',
        '`measures.orders.agg_time_dimension`: `"day"` -> `"shipped"`',
    ):
        assert line in report


def test_owners_synonyms_dimensions_teams_and_columns(tmp_path):
    semantic, manifest = copy.deepcopy(SEMANTIC), copy.deepcopy(MANIFEST)
    semantic["metrics"][0]["config"]["meta"] = {"owner": "shop", "synonyms": ["sales"]}
    semantic["semantic_models"][0]["dimensions"] = [{"name": "city"}]
    manifest["groups"] = {"group.x.desk": {"name": "desk"}}

    report = "\n".join(
        platform_diff.describe(
            definitions(tmp_path / "old"),
            definitions(tmp_path / "new", semantic, manifest, {"core.sales.day", "core.sales.tax"}),
            [],
        )
    )

    assert '  - `config.meta.owner`: `"ann"` -> `"shop"`' in report
    assert '  - `config.meta.synonyms`: `["total takings"]` -> `["sales"]`' in report
    for line in (
        "- dimension added: `sale__city`",
        "- dimension removed: `sale__country`",
        "- team added: `desk`",
        "- team removed: `shop`",
        "- column added: `core.sales.tax`",
        "- column removed: `core.sales.amount`",
    ):
        assert line in report


def test_descriptions_of_tables_columns_and_dimensions(tmp_path):
    def side(name, table, day, country, alias="sales"):
        semantic = copy.deepcopy(SEMANTIC)
        semantic["semantic_models"][0]["dimensions"] = [{"name": "country", "description": country}]
        model = {
            "resource_type": "model",
            "schema": "core",
            "alias": alias,
            "description": table,
            "columns": {
                "day": {"name": "day", "description": day},
                "amount": {"name": "amount", "description": "In euros."},
            },
        }
        return definitions(tmp_path / name, semantic, MANIFEST | {"nodes": {"model.x": model}})

    old = side("old", "Sales.\n", "", "Where.")
    [report] = platform_diff.describe(old, side("new", "All sales.", "Day of sale.", None), [])

    assert report.splitlines() == [
        "## Descriptions",
        "",
        '- column `core.sales.day`: none -> `"Day of sale."`',
        '- dimension `sale__country`: `"Where."` -> none',
        '- table `core.sales`: `"Sales."` -> `"All sales."`',
    ]
    # A table Claude may not read isn't reported.
    other = side("other", "Raw sales.", "Any day.", "Where.", alias="raw_sales")
    assert not any(kind != "dimension" for kind, _ in other.descriptions)


def rows(*values, **fields):
    return {
        "columns": ["country", "takings"],
        "rows": [list(v) for v in values],
        "truncated": False,
        "row_limit": 100,
        **fields,
    }


def results(monkeypatch, old, new):
    """Answer each query of the two platforms, "old" and "new", from a table by eval query."""
    by_side = {"old": old, "new": new}

    def run(platform, queries):
        return [], [by_side[platform][",".join(q.metrics)] for q in queries]

    monkeypatch.setattr(reference, "run", run)


def test_different_results_and_references_that_no_longer_work(monkeypatch):
    evals = [
        an_eval("reordered", {"metrics": ["takings"], "group_by": ["country"]}),
        an_eval("changed", {"metrics": ["order_count"]}),
        an_eval("broken", {"metrics": ["gone"]}),
    ]
    counted = {"columns": ["order_count"], "truncated": False, "row_limit": 100}
    gone = {"error": "unknown_metric: @ann\nsee /work/next/dbt ``` <b>"}
    results(
        monkeypatch,
        {"takings": rows(("DE", 1), ("US", 2)), "order_count": {**counted, "rows": [[3]]}},
        {
            "takings": rows(("US", 2), ("DE", 1.0000000000001)),
            "order_count": {**counted, "rows": [[4]]},
            "gone": gone,
        },
    )

    report = "\n".join(
        platform_diff.result_sections("old", "new", evals, {"/work/next": "<platform>"})
    )

    broken, different = report.split("## References with a different result")
    # Platform text is in a code span, on one line, without this machine's paths.
    assert (
        "- `broken`: ````the reference failed: unknown_metric: @ann see <platform>/dbt ``` <b>````"
        in broken
    )
    assert "/work/next" not in report
    assert "`changed`" in different
    assert 'old: `{"order_count": 3}`' in different
    assert 'new: `{"order_count": 4}`' in different
    assert "reordered" not in report


def test_a_different_experiment_result(monkeypatch):
    evals = [an_eval("button", {"experiment": "button"})]
    result = {
        "experiment": "button",
        "variants": [{"variant": "a", "visitors": 5}, {"variant": "b", "visitors": 5}],
        "comparisons": [],
        "excluded_visitors": 0,
    }
    other = {**result, "excluded_visitors": 2}
    monkeypatch.setattr(
        reference, "run", lambda platform, queries: ([], [result if platform == "old" else other])
    )

    report = "\n".join(platform_diff.result_sections("old", "new", evals, {}))

    assert '"excluded_visitors": 2' in report


def test_the_report_is_cut_to_what_github_takes():
    link = "[Compare](https://example.invalid)"
    report = platform_diff.assemble(["## Metrics\n" + "- `x`\n" * 20_000], link)

    assert len(report) <= 65_536
    assert "Cut here" in report
    assert report.endswith(link + "\n")
    assert platform_diff.assemble([], link) == link + "\n"


# A stand-in platform: `make lake` puts the committed definitions where dbt would.
MAKEFILE = """install lake:
	@mkdir -p .venv/bin data dbt/target && touch .venv/bin/python
	@[ $@ = install ] || {{ touch data/catalog.sqlite; cp *.json dbt/target/; echo {0} >> ../runs; }}
"""


@pytest.fixture
def stand_in(tmp_path, monkeypatch):
    # The stand-in has no lake: test_platform_diff_lake.py reads a real one.
    monkeypatch.setattr(platform_diff, "lake_columns", lambda platform: set())
    repo = tmp_path / "repo"
    subprocess.run(["git", "init", "-q", "-b", "main", str(repo)], check=True)
    git = ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.invalid"]
    deployment = tmp_path / "deployment"
    deployment.mkdir()

    class StandIn:
        data = tmp_path / "data"

        def commit(self, name, semantic=SEMANTIC):
            definitions(repo, semantic)
            (repo / "Makefile").write_text(MAKEFILE.format(name))
            (repo / "docs" / "adr").mkdir(parents=True, exist_ok=True)
            (repo / "docs" / "adr" / f"{name}.md").write_text(name)
            subprocess.run([*git, "add", "-A"], check=True)
            subprocess.run([*git, "commit", "-qm", name, "--no-gpg-sign"], check=True)
            return subprocess.run(
                [*git, "rev-parse", "HEAD"], check=True, capture_output=True, text=True
            ).stdout.strip()

        def diff(self, pinned, to=None):
            (deployment / "source.yaml").write_text(
                f"repo: {repo}\nbranch: main\ncommit: {pinned}\npath: ../x\nlake: data\n"
                "tables: [core.sales]\n"
            )
            platform_diff.main(deployment, to, data=self.data)
            report = self.data / "platform-diff.md"
            return report.read_text() if report.exists() else None

        def builds(self):
            runs = self.data / "runs"
            return runs.read_text().split() if runs.exists() else []

    return StandIn()


@pytest.mark.parametrize("to", [None, "full", "short"])
def test_the_pinned_commit_is_up_to_date_and_builds_nothing(stand_in, capsys, to):
    pinned = stand_in.commit("first")
    stand_in.data.mkdir()
    (stand_in.data / "platform-diff.md").write_text("an earlier report")

    report = stand_in.diff(pinned, {None: None, "full": pinned, "short": pinned[:7]}[to])

    assert capsys.readouterr().out == "Up to date\n"
    assert report is None
    assert stand_in.builds() == []
    assert not (stand_in.data / "platform").exists()


@pytest.mark.parametrize("to", [None, "short"])
def test_builds_both_commits_and_writes_the_report(stand_in, tmp_path, to):
    pinned = stand_in.commit("first")
    semantic = copy.deepcopy(SEMANTIC)
    del semantic["metrics"][1]
    new = stand_in.commit("second", semantic)

    report = stand_in.diff(pinned, new[:7] if to else None)

    assert stand_in.builds() == ["first", "second"]
    assert "- removed: `order_count`" in report
    assert "## Decision records\n\n- added: `docs/adr/second.md`" in report
    assert "first.md" not in report
    assert report.endswith(f"/repo/compare/{pinned}...{new})\n")
    assert str(tmp_path / "data") not in report


def test_a_commit_that_is_not_a_hash_is_refused(stand_in):
    pinned = stand_in.commit("first")
    with pytest.raises(SystemExit, match="TO="):
        stand_in.diff(pinned, "--upload-pack=x")
