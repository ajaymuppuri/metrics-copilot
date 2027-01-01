"""The reference check on the connected lake, with eval files made for each test.

No number is hard-coded: the lake isn't ours, and it grows.
"""

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml
from evals.platform import ROOT, find
from evals.reference_check import check
from evals.spec import load_evals

DEPLOYMENT = Path(__file__).resolve().parents[1]
NET = {"metrics": ["net_revenue"]}
BY_DAY = NET | {"group_by": ["metric_time__day"]}
NO_SUCH_DAYS = {"start": "2000-01-01", "end": "2000-01-02"}  # before any platform's first day
EVERY_ROW = "{{ TimeDimension('metric_time', 'day') }} >= '2000-01-01'"
GERMANY = "{{ Dimension('revenue__country_code') }} = 'DE'"


@pytest.fixture(scope="module")
def platform():
    return find(DEPLOYMENT)


def write(folder, **references):
    """One golden eval per reference, named after its keyword, in `folder` as a deployment."""
    golden = folder / "evals" / "golden"
    golden.mkdir(parents=True, exist_ok=True)
    for name, reference in references.items():
        kind = reference if isinstance(reference, dict) else reference[0]
        behaviour = {"differ": "ask_back", "not_certified": "refuse"}.get(
            next(iter(kind)), "answer"
        )
        data = {
            "id": name,
            "question": "What did we make?",
            "category": "trap",
            "behaviour": behaviour,
            "reference": reference,
            "must_say": ["something"],
            "why": "Because.",
            "status": "draft",
        }
        (golden / f"{name}.yaml").write_text(yaml.safe_dump(data))


@pytest.fixture(scope="module")
def report(platform, tmp_path_factory):
    folder = tmp_path_factory.mktemp("deployment")
    write(
        folder,
        total=NET,
        per_day=BY_DAY,
        last_day=BY_DAY | {"order_by": ["-metric_time__day"], "limit": 1},
        no_rows=NET | NO_SUCH_DAYS,
        one_of_two_empty=[NET, BY_DAY | NO_SUCH_DAYS],
        differ={"differ": ["net_revenue", "gross_billed_revenue"]},
        same={"differ": ["net_revenue", "net_revenue"]},
        two_of_three_same={"differ": ["net_revenue", "net_revenue", "gross_billed_revenue"]},
        differ_no_rows={"differ": ["net_revenue", "gross_billed_revenue"], **NO_SUCH_DAYS},
        mrr={"not_certified": ["MRR"]},
        dispute_rate={"not_certified": ["MRR", "Dispute-Rate"]},
        unknown={"metrics": ["no_such_metric"]},
        no_such_experiment={"experiment": "no_such_experiment"},
        useless_filter=BY_DAY | {"where": [EVERY_ROW]},
        two_useless_filters=[NET | {"where": [EVERY_ROW]}, BY_DAY | {"where": [EVERY_ROW]}],
        useful_filter=NET | {"where": [GERMANY]},
        a_rule={"rule": "a refund is subtracted"},
    )
    return check(platform, load_evals(folder, folder / "behaviour"))


def test_references_that_hold_pass(report):
    assert sorted(report.passed) == [
        "differ",
        "last_day",
        "mrr",
        "per_day",
        "total",
        "two_of_three_same",
        "two_useless_filters",
        "useful_filter",
        "useless_filter",
    ]


def test_a_date_range_before_the_first_day_has_no_rows(report):
    assert "no rows" in report.failed["no_rows"]


def test_every_accepted_query_has_to_pass(report):
    assert report.failed["one_of_two_empty"].startswith("query 2: ")


def test_differ_needs_other_values(report):
    assert "the same value" in report.failed["same"]
    assert "no rows" in report.failed["differ_no_rows"]


def test_a_synonym_is_certified(report):
    assert report.failed["dispute_rate"].endswith(": Dispute-Rate")


def test_an_error_fails_its_own_eval_only(report):
    assert "unknown_metric: " in report.failed["unknown"]
    assert "unknown_experiment: " in report.failed["no_such_experiment"]
    assert sorted(report.failed) == [
        "differ_no_rows",
        "dispute_rate",
        "no_rows",
        "no_such_experiment",
        "one_of_two_empty",
        "same",
        "unknown",
    ]


def test_only_a_filter_that_changes_nothing_is_a_warning(report):
    assert sorted(report.warnings) == ["two_useless_filters", "useless_filter"]


def test_every_query_keeps_its_warning(report):
    assert report.warnings["two_useless_filters"] == (
        "query 1: the same rows without its where; query 2: the same rows without its where"
    )


def test_a_rule_is_listed_and_not_counted_as_passed(report):
    assert report.rules == {"a_rule": "a refund is subtracted"}


def run_command(folder):
    """`make references-check` on `folder` as the deployment, without any Anthropic key."""
    shutil.copy(DEPLOYMENT / "source.yaml", folder)
    env = {k: v for k, v in os.environ.items() if not k.startswith("ANTHROPIC_")}
    return subprocess.run(
        [sys.executable, "-m", "evals.reference_check", str(folder)],
        env=env | {"PYTHONPATH": str(ROOT / "packages")},
        capture_output=True,
        text=True,
        check=False,
    )


def test_the_command_prints_each_failure_and_exits_1_without_editing(tmp_path):
    write(tmp_path, total=NET, unknown={"metrics": ["no_such_metric"]}, a_rule={"rule": "r"})
    files = sorted((tmp_path / "evals" / "golden").iterdir())
    before = [file.read_bytes() for file in files]

    done = run_command(tmp_path)

    assert done.returncode == 1
    failure, rule, counts = done.stdout.splitlines()
    assert failure.startswith("FAIL unknown: the reference failed: unknown_metric: ")
    assert rule == "RULE a_rule: r"
    assert counts == "1 passed, 1 failed, 1 rule"
    assert [file.read_bytes() for file in files] == before


def test_a_warning_does_not_fail_the_command(tmp_path):
    write(tmp_path, useless_filter=NET | {"where": [EVERY_ROW]})
    done = run_command(tmp_path)
    assert done.returncode == 0
    assert done.stdout.splitlines() == [
        "WARN useless_filter: the same rows without its where",
        "1 passed, 0 failed, 0 rule",
    ]


def test_no_evals_is_a_clear_message_and_exit_0(tmp_path):
    done = run_command(tmp_path)
    assert (done.returncode, done.stdout) == (0, "No evals with a reference to check.\n")
