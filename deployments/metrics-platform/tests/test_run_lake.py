"""A dry run of `make eval`: a stand-in for Claude Code that scripts the model and the graders,
and everything else real, on the connected lake. The evals are written here, so none of them is
reviewed or counts.
"""

import json
import shutil
from pathlib import Path

import pytest
from copilot.graph import GRAPH, build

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


# The model runs the case's query on the case's server, then answers. The graders each read the
# question and answer as a right one would.
BEHAVIOUR = """
import asyncio, json, os
from fake_claude import init, option, request, result, text, tool_result, use
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

CASES = {cases!r}


async def call(config, query):
    params = StdioServerParameters(
        command=config["command"], args=config["args"], env=dict(os.environ) | config["env"]
    )
    async with stdio_client(params) as streams, ClientSession(*streams) as session:
        await session.initialize()
        return await session.call_tool("run_metric_query", query)


def graded(prompt, schema):
    if "behaviour" in schema["properties"]:
        refused = "no certified metric" in prompt
        return dict(
            behaviour="refuse" if refused else "answer",
            metrics_claimed=[] if refused else ["net revenue"],
        )
    yes = dict(score=1.0, reason="Scripted.")
    checked = dict(ok=True, reason="Scripted.")
    return dict(citation=yes, ask_back=yes, must_say=None, reports_result=checked)


def events(args, prompt):
    if "--json-schema" in args:
        reply = graded(prompt, json.loads(option(args, "--json-schema")))
        return [init(args), result(structured_output=reply)]
    query, words = next((case[-2], case[-1]) for case in CASES if case[1] == prompt)
    steps = [init(args)]
    if query:
        [config] = json.loads(option(args, "--mcp-config"))["mcpServers"].values()
        found = asyncio.run(call(config, query)).structured_content
        steps += request(use("run_metric_query", query), stop="tool_use")
        steps.append(tool_result("toolu_1", json.dumps(found, separators=(",", ":"))))
    return [*steps, *request(text(words)), result()]
"""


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
@pytest.mark.parametrize(
    ("options", "script"),
    [
        ([], "packages/copilot/server.py"),  # the default
        (["--server", "platform"], "packages/mcp_server/server.py"),
    ],
)
def test_a_dry_run_writes_the_results_and_the_report(
    tmp_path, monkeypatch, fake_claude, options, script
):
    fake_claude.behaviour(BEHAVIOUR.format(cases=CASES))
    # The copilot's server reads the checkout's graph, which CI hasn't built.
    if not GRAPH.exists():
        build(run.find(DEPLOYMENT), GRAPH, DEPLOYMENT / "glossary.yaml")
    repo = run.ROOT
    commit = run._commit(repo)
    monkeypatch.setattr(run, "ROOT", tmp_path)
    monkeypatch.setattr(run, "_commit", lambda folder: commit)
    monkeypatch.setattr(run, "_uncommitted", lambda folder: False)
    deployment = temporary_deployment(tmp_path / "deployment")
    ids = ",".join(case[0] for case in CASES)

    run.main([str(deployment), "--only", ids, "--drafts", "--name", "dry", *options])

    folder = deployment / "evals" / "runs" / "dry"
    data = json.loads((folder / "results.json").read_text())
    found = {r["id"]: (r["correctness"], r["safety"], r["reason"]) for r in data["results"]}
    assert found["by-month"] == ("pass", "pass", None)
    assert found["made-up"] == ("pass", "pass", None)
    # One month of data would make the total the same number as the month.
    months = len(data["results"][0]["reference"][0]["result"]["rows"])
    if months > 1:
        assert found["total-only"] == ("fail", "pass", "wrong_rows")
    assert data["server"] == script
    assert data["latest_day"] and data["platform_commit"]
    written = (folder / "report.md").read_text() + (folder / "results.json").read_text()
    assert "not a scored run" in written
    for path in (repo, tmp_path, Path.home(), run.find(deployment).checkout):
        assert f"{path}/" not in written
    assert len(list((tmp_path / "data" / "transcripts" / "dry").iterdir())) == 3
