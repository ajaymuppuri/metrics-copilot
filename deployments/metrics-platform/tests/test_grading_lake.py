"""The names the extraction is told to use, against the connected platform's metrics.

Real rows are graded against a reference in `test_run_lake.py`, and a reference that fails beside
others that don't is in `test_reference_check_lake.py`.
"""

import re
from pathlib import Path

from evals.extract import SYSTEM, Extraction
from evals.grade import grade
from evals.platform import find
from evals.spec import Behaviour, Eval
from evals.transcript import Outcome, Transcript

from evals import reference


def test_the_experiment_names_the_extraction_is_told_to_use_are_certified():
    names = re.findall(r'"(experiment [a-z ]+)"', SYSTEM)
    assert len(names) == 4
    metrics, _ = reference.run(find(Path(__file__).resolve().parents[1]), [])
    assert all(metric["certified"] for metric in metrics)
    eval = Eval(
        id="a-rule",
        question="How did the test go?",
        category="experiment",
        behaviour="answer",
        reference={"rule": "names only"},
        must_say=["names"],
        why="No query to run.",
        status="draft",
    )
    transcript = Transcript(
        question=eval.question, model="m", outcome=Outcome.COMPLETED, stop_reason="end_turn"
    )
    extraction = Extraction(behaviour=Behaviour.ANSWER, metrics_claimed=names)
    assert grade(eval, transcript, extraction, metrics, []).uncertified == []
