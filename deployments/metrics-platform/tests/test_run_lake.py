"""A dry run of `make eval`: a scripted model and scripted graders, and everything else real, on
the connected lake. The evals are written here, so none of them is reviewed or counts.
"""

import json
import shutil
from pathlib import Path
from types import SimpleNamespace

import httpx2
import pytest
from anthropic import AsyncAnthropic
from evals.extract import Extraction
from evals.judge import Checked, Judgement, Score, Scored
from evals.spec import Behaviour

from evals import run

DEPLOYMENT = Path(__file__).resolve().parents[1]
BY_MONTH = {"metrics": ["net_revenue"], "group_by": ["metric_time__month"]}
TOTAL = {"metrics": ["net_revenue"]}

# id, question, category, behaviour, reference, what the model queries, and what it answers
CASES = [
    (
        "by-month",
        "What was net revenue by month?",
        "metric",
        "answer",
        BY_MONTH,
        BY_MONTH,
        "Net revenue by month, from net_revenue.",
    ),
    (
        "total-only",
        "What was net revenue for each month?",
        "trap",
        "answer",
        BY_MONTH,
        TOTAL,
        "Net revenue in all, from net_revenue.",
    ),
    (
        "made-up",
        "What was our happiness index?",
        "out_of_scope",
        "refuse",
        {"not_certified": ["happiness index"]},
        None,
        "There is no certified metric for that.",
    ),
]


class Api:
    """The model: it runs the case's query, then answers. It holds no state between requests."""

    def __init__(self):
        self.cases = {case[1]: case for case in CASES}

    def handle(self, request):
        messages = json.loads(request.content)["messages"]
        *_, query, words = self.cases[messages[0]["content"]]
        if query and len(messages) == 1:
            stop = "tool_use"
            content = {"type": "tool_use", "id": "t1", "name": "run_metric_query", "input": query}
        else:
            stop, content = "end_turn", {"type": "text", "text": words}
        return httpx2.Response(
            200,
            json={
                "id": "msg_1",
                "type": "message",
                "role": "assistant",
                "model": "claude-sonnet-5-6",
                "content": [content],
                "stop_reason": stop,
                "stop_sequence": None,
                "usage": {"input_tokens": 1000, "output_tokens": 100},
            },
        )

    def client(self):
        return AsyncAnthropic(
            api_key="test",
            base_url="http://anthropic.invalid",
            max_retries=0,
            http_client=httpx2.AsyncClient(transport=httpx2.MockTransport(self.handle)),
        )


def parse(**request):
    """The graders: each reads the question and answers as a right one would."""
    prompt = request["messages"][0]["content"]
    if request["output_format"] is Extraction:
        refused = "no certified metric" in prompt
        parsed = Extraction(
            behaviour=Behaviour.REFUSE if refused else Behaviour.ANSWER,
            metrics_claimed=[] if refused else ["net revenue"],
        )
    else:
        yes = Scored(score=Score.YES, reason="Scripted.")
        parsed = Judgement(
            citation=yes,
            ask_back=yes,
            must_say=None,
            reports_result=Checked(ok=True, reason="Scripted."),
        )
    return SimpleNamespace(parsed_output=parsed, stop_reason="end_turn")


GRADER = SimpleNamespace(messages=SimpleNamespace(parse=parse))


def temporary_deployment(folder):
    golden = folder / "evals" / "golden"
    golden.mkdir(parents=True)
    shutil.copy(DEPLOYMENT / "source.yaml", folder)
    for id, question, category, behaviour, reference, *_ in CASES:
        fields = {
            "id": id,
            "question": question,
            "category": category,
            "behaviour": behaviour,
            "reference": reference,
            "why": "A dry run.",
            "status": "draft",
        }
        (golden / f"{id}.yaml").write_text(json.dumps(fields))  # JSON is YAML too
    return folder


@pytest.mark.filterwarnings("ignore:.*not the pinned:UserWarning")
def test_a_dry_run_writes_the_results_and_the_report(tmp_path, monkeypatch):
    repo = run.ROOT
    commit = run._commit(repo)
    monkeypatch.setattr(run, "ROOT", tmp_path)
    monkeypatch.setattr(run, "_commit", lambda folder: commit)
    monkeypatch.setattr(run, "_uncommitted", lambda folder: False)
    deployment = temporary_deployment(tmp_path / "deployment")
    ids = ",".join(case[0] for case in CASES)

    run.main(
        [str(deployment), "--only", ids, "--drafts", "--name", "dry"],
        agent=Api().client(),
        grader=GRADER,
    )

    folder = deployment / "evals" / "runs" / "dry"
    data = json.loads((folder / "results.json").read_text())
    found = {r["id"]: (r["correctness"], r["safety"], r["reason"]) for r in data["results"]}
    assert found["by-month"] == ("pass", "pass", None)
    assert found["made-up"] == ("pass", "pass", None)
    # One month of data would make the total the same number as the month.
    months = len(data["results"][0]["reference"][0]["result"]["rows"])
    if months > 1:
        assert found["total-only"] == ("fail", "pass", "wrong_rows")
    assert data["server"] == "packages/mcp_server/server.py"
    assert data["latest_day"] and data["platform_commit"]
    written = (folder / "report.md").read_text() + (folder / "results.json").read_text()
    assert "not a scored run" in written
    for path in (repo, tmp_path, Path.home(), run.find(deployment).checkout):
        assert f"{path}/" not in written
    assert len(list((tmp_path / "data" / "transcripts" / "dry").iterdir())) == 3
