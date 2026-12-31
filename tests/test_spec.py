import datetime as dt
import re

import pytest
import yaml
from evals.platform import ROOT

from evals import spec

METRICS = {"metrics": ["net_revenue"], "start": dt.date(2026, 11, 1), "end": dt.date(2026, 11, 30)}
EXPERIMENT = {"experiment": "button_text", "start": None, "end": None}
DIFFER = {"differ": ["net_revenue", "gross_billed_revenue"]}
NOT_CERTIFIED = {"not_certified": ["MRR"]}
RULE = {"rule": "a refund and a lost chargeback are both subtracted"}


def make(**fields):
    """A valid golden eval, changed by `fields`; a field set to ... is left out."""
    data = {
        "id": "one",
        "question": "What was net revenue in November 2026?",
        "category": "metric",
        "behaviour": "answer",
        "reference": METRICS,
        "why": "Because.",
        "status": "draft",
        **fields,
    }
    return {key: value for key, value in data.items() if value is not ...}


@pytest.fixture
def folders(tmp_path):
    golden = tmp_path / "evals" / "golden"
    behaviour = tmp_path / "behaviour"
    golden.mkdir(parents=True)
    behaviour.mkdir()

    class Folders:
        def write(self, data, name=None, folder="golden"):
            path = {"golden": golden, "behaviour": behaviour}[folder]
            (path / (name or f"{data['id']}.yaml")).write_text(yaml.safe_dump(data))

        def load(self):
            return spec.load_evals(tmp_path, behaviour)

    return Folders()


@pytest.mark.parametrize(
    ("behaviour", "reference", "kind"),
    [
        ("answer", METRICS, "metrics"),
        ("answer", [METRICS, METRICS | {"group_by": ["revenue__org_id"]}], "metrics"),
        ("answer", EXPERIMENT, "experiment"),
        ("answer", [EXPERIMENT, EXPERIMENT], "experiment"),
        ("answer", RULE, "rule"),
        ("ask_back", DIFFER, "differ"),
        ("refuse", NOT_CERTIFIED, "not_certified"),
    ],
)
def test_loads_a_golden_eval_of_each_behaviour_and_kind(folders, behaviour, reference, kind):
    folders.write(make(behaviour=behaviour, reference=reference, must_say=["a fact"]))
    (loaded,) = folders.load()
    assert loaded.behaviour == behaviour
    assert {query.kind for query in loaded.reference} == {kind}
    assert len(loaded.reference) == (len(reference) if isinstance(reference, list) else 1)


def test_accepted_queries_may_mix_metrics_and_experiment_queries(folders):
    folders.write(make(reference=[EXPERIMENT, METRICS]))
    (loaded,) = folders.load()
    assert [query.kind for query in loaded.reference] == ["experiment", "metrics"]


@pytest.mark.parametrize("behaviour", ["refuse", "ask_back"])
def test_loads_a_behaviour_eval(folders, behaviour):
    folders.write(make(behaviour=behaviour, reference=...), folder="behaviour")
    (loaded,) = folders.load()
    assert loaded.reference is None


def test_loads_an_approved_eval(folders):
    folders.write(make(status="approved", reviewed_on=dt.date(2026, 12, 24)))
    assert folders.load()[0].reviewed_on == dt.date(2026, 12, 24)


@pytest.mark.parametrize(
    ("fields", "message"),
    [
        ({"expected": 5}, "expected: Extra inputs are not permitted"),
        ({"reference": METRICS | {"group": []}}, "group: Extra inputs are not permitted"),
        ({"status": "approved"}, "an approved eval needs reviewed_on"),
        ({"reviewed_on": dt.date(2026, 12, 24)}, "a draft has no reviewed_on"),
        ({"behaviour": "refuse"}, "a metrics reference doesn't fit behaviour refuse"),
        ({"behaviour": "ask_back", "reference": RULE}, "a rule reference doesn't fit"),
        ({"behaviour": "ask_back", "reference": {"differ": ["net_revenue"]}}, "at least 2 items"),
        ({"reference": DIFFER}, "a differ reference doesn't fit behaviour answer"),
        ({"reference": NOT_CERTIFIED}, "a not_certified reference doesn't fit behaviour answer"),
        ({"reference": ...}, "a golden eval needs a reference"),
        ({"reference": []}, "at least 1 item"),
        ({"reference": METRICS | {"limit": 3}}, "a limit needs an order_by"),
        ({"reference": METRICS | EXPERIMENT}, "exactly one kind"),
        ({"reference": {"start": None}}, "exactly one kind"),
        ({"reference": [METRICS, RULE]}, "can be a list"),
        ({"behaviour": "ask_back", "reference": [DIFFER, DIFFER]}, "can be a list"),
        ({"reference": RULE}, "a rule reference needs must_say"),
        ({"why": ...}, "why: Field required"),
        ({"why": " "}, "why: String should have at least 1 character"),
    ],
)
def test_rejects_an_invalid_golden_eval(folders, fields, message):
    folders.write(make(**fields))
    with pytest.raises(spec.EvalError, match=re.escape(message)) as error:
        folders.load()
    assert "one.yaml: " in str(error.value)


@pytest.mark.parametrize(
    ("fields", "message"),
    [
        ({"behaviour": "refuse", "reference": NOT_CERTIFIED}, "a behaviour eval has no reference"),
        ({"reference": ...}, "a behaviour eval is refuse or ask_back"),
        ({"behaviour": "refuse", "reference": ..., "user": "u"}, "a behaviour eval has no user"),
    ],
)
def test_rejects_an_invalid_behaviour_eval(folders, fields, message):
    folders.write(make(**fields), folder="behaviour")
    with pytest.raises(spec.EvalError, match=message):
        folders.load()


def test_rejects_an_id_that_differs_from_the_file_name(folders):
    folders.write(make(), name="two.yaml")
    with pytest.raises(spec.EvalError, match="id 'one' differs from the file name"):
        folders.load()


def test_rejects_an_id_used_in_both_folders(folders):
    folders.write(make())
    folders.write(make(behaviour="refuse", reference=...), folder="behaviour")
    with pytest.raises(spec.EvalError, match="duplicate id"):
        folders.load()


def test_names_every_invalid_file(folders):
    folders.write(make(why=...))
    folders.write(make(), name="two.yml")
    folders.write(make(), name="three.yaml", folder="behaviour")
    with pytest.raises(spec.EvalError) as error:
        folders.load()
    assert [name in str(error.value) for name in ("one.yaml", "two.yml", "three.yaml")] == [
        True
    ] * 3


def test_a_file_that_is_not_yaml_is_invalid(folders, tmp_path):
    (tmp_path / "evals" / "golden" / "one.yaml").write_text("id: [")
    with pytest.raises(spec.EvalError, match="one.yaml"):
        folders.load()


@pytest.mark.parametrize(
    ("key", "lines"),
    [
        ("reference", "reference: {metrics: [a]}\nreference: {experiment: b}"),
        ("where", "reference: {metrics: [a], where: [x], where: [y]}"),
    ],
)
def test_rejects_a_key_written_twice(folders, tmp_path, key, lines):
    text = yaml.safe_dump(make(reference=...)) + lines
    (tmp_path / "evals" / "golden" / "one.yaml").write_text(text)
    with pytest.raises(spec.EvalError, match=f"one.yaml: key '{key}' is written twice"):
        folders.load()


def test_empty_and_missing_folders_hold_no_evals(folders, tmp_path):
    assert folders.load() == []
    assert spec.load_evals(tmp_path / "nothing", tmp_path / "nowhere") == []


def test_evals_check_prints_the_counts_and_fails_on_an_invalid_file(
    folders, tmp_path, monkeypatch, capsys
):
    # main() reads the repo's behaviour folder, which holds no drafts of this test.
    monkeypatch.setattr(spec.load_evals, "__defaults__", (tmp_path / "behaviour",))
    folders.write(make())
    folders.write(
        make(id="two", category="trap", status="approved", reviewed_on=dt.date(2026, 12, 24))
    )
    spec.main(tmp_path)
    assert capsys.readouterr().out.splitlines() == [
        "category           draft  approved     total",
        "metric                 1         0         1",
        "experiment             0         0         0",
        "trap                   0         1         1",
        "out_of_scope           0         0         0",
        "sql                    0         0         0",
        "investigation          0         0         0",
        "total                  1         1         2",
    ]
    folders.write(make(id="three", why=...))
    with pytest.raises(SystemExit) as error:
        spec.main(tmp_path)
    assert "three.yaml: why: Field required" in error.value.code  # a message, so exit 1


def test_the_examples_in_the_readme_are_valid(folders):
    text = (ROOT / "evals" / "README.md").read_text()
    examples = [
        yaml.safe_load(block) for block in re.findall(r"```yaml\n(.*?)```", text, re.DOTALL)
    ]
    assert [e["behaviour"] for e in examples] == ["answer", "ask_back", "refuse"]
    for example in examples:
        folders.write(example, folder="golden" if "reference" in example else "behaviour")
    assert len(folders.load()) == 3


def test_a_user_is_one_of_the_deployments(folders, tmp_path):
    (tmp_path / "users.yaml").write_text("keeper: shopkeepers\n")
    folders.write(make(user="keeper"))
    (loaded,) = folders.load()
    assert loaded.user == "keeper"
    folders.write(make(user="stranger"))
    with pytest.raises(spec.EvalError, match="user 'stranger' is not in"):
        folders.load()


def test_without_a_users_file_no_user_is_known(folders):
    folders.write(make(user="keeper"))
    with pytest.raises(spec.EvalError, match="user 'keeper' is not in"):
        folders.load()


def test_the_repos_team_evals_ask_as_their_users():
    evals = spec.load_evals(ROOT / "deployments" / "metrics-platform")
    assert {e.id: e.user for e in evals if e.user} == {
        "net-revenue-early-november-sales": "sales-user",
        "revenue-early-november-finance": "finance-user",
        "revenue-early-november-product": "product-user",
        "revenue-early-november-sales": "sales-user",
        "sales-revenue-early-november-finance": "finance-user",
    }
