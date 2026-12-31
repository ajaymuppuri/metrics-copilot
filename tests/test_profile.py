"""Who is asking (ADR-0015), on a graph of the test's own with one team, without a platform."""

import os
import subprocess
import sys
from pathlib import Path

import pytest
from copilot import server as copilot
from copilot.graph import build
from copilot.profile import VARIABLE, Profile, resolve_profile
from evals.agent import as_user, mcp_server
from test_graph import shop

# Starts the server on a graph of the test's own, not the checkout's data/.
ON_GRAPH = (
    "import sys; from pathlib import Path; sys.path.insert(0, sys.argv.pop(1));"
    "from copilot import context, server; context.GRAPH = Path(sys.argv.pop(1));"
    "server.main(sys.argv[1:])"
)


@pytest.fixture
def deployment(tmp_path):
    source = "repo: https://example.com/metrics\ncommit: abc\npath: x\nlake: data\ntables: []\n"
    (tmp_path / "source.yaml").write_text(source)
    (tmp_path / "users.yaml").write_text("keeper: shopkeepers\n")
    build(shop(tmp_path, "country"), tmp_path / "context.duckdb")
    return tmp_path


def start(deployment, user, graph="context.duckdb"):
    """The server's run, with `user` as COPILOT_USER, when nothing is sent to it."""
    env = {name: value for name, value in os.environ.items() if name != VARIABLE}
    env["METRICS_PLATFORM_DIR"] = str(deployment / "nowhere")
    if user:
        env[VARIABLE] = user
    packages = Path(copilot.__file__).parents[1]
    args = [sys.executable, "-c", ON_GRAPH, str(packages), str(deployment / graph)]
    return subprocess.run(
        [*args, str(deployment)],
        env=env,
        input="",
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )


@pytest.mark.parametrize(
    ("user", "profile"),
    [
        (None, Profile()),
        ("", Profile()),
        ("keeper", Profile("keeper", "shopkeepers")),
        ("stranger", Profile("stranger")),
    ],
)
def test_the_user_gives_the_team(deployment, monkeypatch, user, profile):
    monkeypatch.setattr("copilot.context.GRAPH", deployment / "context.duckdb")
    monkeypatch.delenv(VARIABLE, raising=False)
    if user is not None:
        monkeypatch.setenv(VARIABLE, user)
    assert resolve_profile(deployment) == profile


def test_the_server_logs_who_asks(deployment):
    known, unknown = start(deployment, "keeper"), start(deployment, "stranger")
    assert known.returncode == unknown.returncode == 0
    assert "Asking as keeper, team shopkeepers." in known.stderr
    assert "'stranger' is not in" in unknown.stderr


def test_a_team_the_graph_does_not_have_stops_the_server(deployment):
    (deployment / "users.yaml").write_text("keeper: shopkeepers\nother: pirates\n")
    done = start(deployment, "keeper")
    assert done.returncode == 1
    assert "Not a team: pirates (other)" in done.stderr
    assert "Correct the file" in done.stderr


def test_a_missing_graph_stops_the_server_only_with_a_user(deployment):
    done = start(deployment, "keeper", graph="none.duckdb")
    assert done.returncode == 1
    assert "make graph" in done.stderr
    assert start(deployment, None, graph="none.duckdb").returncode == 0


def test_an_eval_asks_as_nobody_whatever_the_shell_holds(deployment, monkeypatch):
    monkeypatch.setenv(VARIABLE, "keeper")
    server = mcp_server("copilot", deployment, shop(deployment, "country"))
    # Claude Code puts the entry's variables over its own.
    assert server.env[VARIABLE] == ""
    assert as_user(server, "other").env == server.env | {VARIABLE: "other"}


@pytest.mark.parametrize(("args", "user"), [([], None), (["USER_ID=finance-user"], "finance-user")])
def test_make_mcp_config_passes_the_user_on(args, user):
    # `echo` stands in for uv, so the recipe prints what it would run.
    command = ["make", "--no-print-directory", "mcp-config", "UV=echo", *args]
    done = subprocess.run(
        command, cwd=Path(__file__).parents[1], check=True, capture_output=True, text=True
    )
    assert done.stdout.endswith(f"--config {user or ''}\n")


def test_only_the_eval_run_says_what_is_left_out(tmp_path, monkeypatch):
    served = []

    async def serve(deployment, profile, off):
        served.append(off)

    monkeypatch.setattr(copilot, "serve", serve)
    platform = shop(tmp_path, "country")
    for off in ((), ("adr", "columns")):
        # The first argument is the server's file.
        copilot.main(mcp_server("copilot", tmp_path, platform, off).args[1:])
    assert [list(off) for off in served] == [[], ["adr", "columns"]]


def test_an_unknown_piece_stops_the_server_at_its_start(tmp_path):
    with pytest.raises(SystemExit, match="No such piece of context: joy"):
        copilot.main([str(tmp_path), copilot.OFF_OPTION, "joy"])
