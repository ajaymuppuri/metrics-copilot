"""The eval format and its loader (ADR-0018). `evals/README.md` explains the fields.

python -m evals.spec <deployment folder>    (`make evals-check`)
"""

import datetime as dt
import sys
from collections import Counter
from enum import StrEnum
from pathlib import Path
from typing import Annotated, Any, ClassVar

import yaml
from copilot.profile import users
from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Discriminator,
    Field,
    StringConstraints,
    Tag,
    ValidationError,
    model_validator,
)

from evals.platform import ROOT

# The rule tests that hold for any data platform (ADR-0016).
BEHAVIOUR_DIR = ROOT / "evals" / "behaviour"

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class Category(StrEnum):
    METRIC = "metric"
    EXPERIMENT = "experiment"
    TRAP = "trap"
    OUT_OF_SCOPE = "out_of_scope"
    SQL = "sql"
    INVESTIGATION = "investigation"  # why a number changed (ADR-0041)


class Behaviour(StrEnum):
    ANSWER = "answer"
    REFUSE = "refuse"
    ASK_BACK = "ask_back"


class Status(StrEnum):
    DRAFT = "draft"
    APPROVED = "approved"


class Kind(StrEnum):
    """The kinds of reference. Each value is also the field that marks the kind in the file."""

    METRICS = "metrics"
    EXPERIMENT = "experiment"
    SQL = "sql"
    ALL = "all"
    DIFFER = "differ"
    NOT_CERTIFIED = "not_certified"
    RULE = "rule"


class EvalError(Exception):
    """One or more eval files are invalid."""


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class MetricsQuery(Strict):
    """The arguments of `run_metric_query`."""

    kind: ClassVar = Kind.METRICS
    metrics: list[Text] = Field(min_length=1)
    group_by: list[Text] = []
    where: list[Text] = []
    order_by: list[Text] = []
    start: dt.date | None = None
    end: dt.date | None = None
    limit: int | None = Field(None, gt=0)

    @model_validator(mode="after")
    def _a_limit_is_ordered(self):
        # Without an order, which rows the limit keeps changes from run to run.
        if self.limit and not self.order_by:
            raise ValueError("a limit needs an order_by")
        return self


class ExperimentQuery(Strict):
    """The arguments of `get_experiment_results`."""

    kind: ClassVar = Kind.EXPERIMENT
    experiment: Text
    start: dt.date | None = None
    end: dt.date | None = None


class SqlQuery(Strict):
    """A query for `run_sql`, under the same rules as Claude's (ADR-0033, ADR-0034)."""

    kind: ClassVar = Kind.SQL
    sql: Text


class Differ(Strict):
    """Readings of a question whose numbers differ, so the right answer asks which is meant."""

    kind: ClassVar = Kind.DIFFER
    differ: list[Text] = Field(min_length=2)
    start: dt.date | None = None
    end: dt.date | None = None


class NotCertified(Strict):
    """Words that must not be a certified metric."""

    kind: ClassVar = Kind.NOT_CERTIFIED
    not_certified: list[Text] = Field(min_length=1)


class Rule(Strict):
    """A rule an answer without a query states."""

    kind: ClassVar = Kind.RULE
    rule: Text


# A query whose result an answer is graded on.
Query = MetricsQuery | ExperimentQuery | SqlQuery
QUERY_KINDS = (Kind.METRICS, Kind.EXPERIMENT, Kind.SQL)
# The kinds of reference a golden eval of each behaviour may have.
FITS = {
    Behaviour.ANSWER: (*QUERY_KINDS, Kind.ALL, Kind.RULE),
    Behaviour.ASK_BACK: (Kind.DIFFER,),
    Behaviour.REFUSE: (Kind.NOT_CERTIFIED,),
}


def _kind(value: object) -> str | None:
    if not isinstance(value, dict):
        return getattr(value, "kind", None)
    kinds = [kind for kind in Kind if kind in value]
    return kinds[0] if len(kinds) == 1 else None


class All(Strict):
    """Queries that an answer needs together, as an investigation does (ADR-0041)."""

    kind: ClassVar = Kind.ALL
    all: list[
        Annotated[
            Annotated[MetricsQuery, Tag(Kind.METRICS)]
            | Annotated[ExperimentQuery, Tag(Kind.EXPERIMENT)]
            | Annotated[SqlQuery, Tag(Kind.SQL)],
            Discriminator(
                _kind,
                custom_error_type="query_kind",
                custom_error_message="Each query in all has one kind: " + ", ".join(QUERY_KINDS),
            ),
        ]
    ] = Field(min_length=2)


Reference = Annotated[
    Annotated[MetricsQuery, Tag(Kind.METRICS)]
    | Annotated[ExperimentQuery, Tag(Kind.EXPERIMENT)]
    | Annotated[SqlQuery, Tag(Kind.SQL)]
    | Annotated[All, Tag(Kind.ALL)]
    | Annotated[Differ, Tag(Kind.DIFFER)]
    | Annotated[NotCertified, Tag(Kind.NOT_CERTIFIED)]
    | Annotated[Rule, Tag(Kind.RULE)],
    Discriminator(
        _kind,
        custom_error_type="reference_kind",
        custom_error_message="A reference has exactly one kind: " + ", ".join(Kind),
    ),
]


class Eval(Strict):
    id: Text
    question: Text
    # Who asks, a user of the deployment's users.yaml. None: nobody, so no team.
    user: Text | None = None
    category: Category
    behaviour: Behaviour
    # Always a list: a single query in the file is a list of one.
    reference: (
        Annotated[
            list[Reference],
            BeforeValidator(lambda value: value if isinstance(value, list) else [value]),
            Field(min_length=1),
        ]
        | None
    ) = None
    must_say: list[Text] = []
    why: Text
    status: Status
    reviewed_on: dt.date | None = None

    @model_validator(mode="after")
    def _fields_fit_together(self):
        if self.status == Status.APPROVED and self.reviewed_on is None:
            raise ValueError("an approved eval needs reviewed_on")
        if self.status == Status.DRAFT and self.reviewed_on is not None:
            raise ValueError("a draft has no reviewed_on")
        kinds = {query.kind for query in self.reference or []}
        if not kinds:
            return self
        if len(self.reference) > 1 and not kinds <= set(QUERY_KINDS):
            raise ValueError("only metrics, experiment and sql queries can be a list")
        if unfit := sorted(kinds - set(FITS[self.behaviour])):
            raise ValueError(f"a {unfit[0]} reference doesn't fit behaviour {self.behaviour}")
        if Kind.RULE in kinds and not self.must_say:
            raise ValueError("a rule reference needs must_say")
        return self

    @property
    def needs_all(self) -> bool:
        """Whether an answer needs every query of the reference, and not just one."""
        return any(wanted.kind == Kind.ALL for wanted in self.reference or [])

    @property
    def references(self) -> list[Any]:
        """The reference, with the queries of `all` as a list."""
        found = self.reference or []
        return list(found[0].all) if self.needs_all else list(found)


class _Loader(yaml.SafeLoader):
    """SafeLoader keeps the last of a repeated key, which would silently drop the first."""

    def construct_mapping(self, node, deep=False):
        seen = set()
        for key, _ in node.value:
            if isinstance(key, yaml.ScalarNode):
                if (key.tag, key.value) in seen:
                    line = key.start_mark.line + 1
                    raise ValueError(f"key {key.value!r} is written twice (line {line})")
                seen.add((key.tag, key.value))
        return super().construct_mapping(node, deep)


def load_yaml(path: Path) -> Any:
    """What a hand-written file that decides a grade holds. A repeated key is an error."""
    return yaml.load(path.read_text(encoding="utf-8"), _Loader)


def _load(path: Path, golden: bool, known: dict[str, str]) -> Eval:
    if not path.is_file() or path.suffix != ".yaml":
        raise ValueError("not an eval: every file here is <id>.yaml")
    loaded = Eval.model_validate(load_yaml(path))
    if loaded.id != path.stem:
        raise ValueError(f"id {loaded.id!r} differs from the file name")
    if loaded.user and not golden:
        raise ValueError("a behaviour eval has no user: a user belongs to one deployment")
    if loaded.user and loaded.user not in known:
        raise ValueError(f"user {loaded.user!r} is not in the deployment's users.yaml")
    if golden and loaded.reference is None:
        raise ValueError("a golden eval needs a reference")
    if not golden and loaded.behaviour == Behaviour.ANSWER:
        raise ValueError("a behaviour eval is refuse or ask_back")
    if not golden and loaded.reference is not None:
        raise ValueError("a behaviour eval has no reference: that needs to know the data")
    return loaded


def load_evals(deployment: Path, behaviour_dir: Path = BEHAVIOUR_DIR) -> list[Eval]:
    """The golden evals of `deployment` and the behaviour evals, sorted by id.

    A missing or empty folder holds none. Raises EvalError naming every invalid file.
    """
    evals: list[Eval] = []
    problems: list[str] = []
    seen: dict[str, Path] = {}
    known = users(deployment)
    for folder, golden in ((deployment / "evals" / "golden", True), (behaviour_dir, False)):
        for path in sorted(folder.glob("[!.]*")):
            # By file name, which is the id: an invalid file still takes its name.
            if path.stem in seen:
                problems.append(f"{path}: duplicate id, also {seen[path.stem]}")
            seen[path.stem] = path
            try:
                evals.append(_load(path, golden, known))
            except (ValueError, yaml.YAMLError) as error:  # ValidationError is a ValueError
                problems.append(f"{path}: {_message(error)}")
    if problems:
        raise EvalError("\n".join(problems))
    return sorted(evals, key=lambda e: e.id)


def _message(error: Exception) -> str:
    if not isinstance(error, ValidationError):
        return str(error)
    return "; ".join(
        ".".join(map(str, e["loc"])) + (": " if e["loc"] else "") + e["msg"] for e in error.errors()
    )


def counts(evals: list[Eval]) -> str:
    """A table of the number of evals by category and status."""
    found = Counter((e.category, e.status) for e in evals)
    rows = [(c, [found[c, s] for s in Status]) for c in Category]
    rows.append(("total", [sum(column) for column in zip(*(n for _, n in rows), strict=True)]))
    lines = [f"{'category':<14}" + "".join(f"{s:>10}" for s in (*Status, "total"))]
    lines += [f"{name:<14}" + "".join(f"{n:>10}" for n in (*ns, sum(ns))) for name, ns in rows]
    return "\n".join(lines)


def main(deployment: Path) -> None:
    if not deployment.is_dir():
        sys.exit(f"No deployment folder: {deployment}")
    try:
        evals = load_evals(deployment)
    except EvalError as error:
        sys.exit(str(error))
    print(counts(evals))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
