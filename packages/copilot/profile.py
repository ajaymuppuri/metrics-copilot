"""Who is asking, and their team (ADR-0015).

A stub stands in for sign-in: COPILOT_USER names a user of the deployment's users.yaml, which maps
each to a team. It proves nothing about who is asking, so it must not guard data. Only this module
reads the two, so that sign-in can replace it: the eval loader asks it who the users are.
"""

import os
import sys
from dataclasses import dataclass
from pathlib import Path

import duckdb
import yaml

from copilot import context
from copilot.teams import team_names

VARIABLE = "COPILOT_USER"


class ProfileError(Exception):
    """The user's team can't be told."""


@dataclass(frozen=True)
class Profile:
    user: str | None = None
    team: str | None = None


def users(deployment: Path) -> dict[str, str]:
    """The deployment's users, each with its team. None without a users.yaml."""
    path = deployment / "users.yaml"
    return (yaml.safe_load(path.read_text()) if path.exists() else None) or {}


def resolve_profile(deployment: Path) -> Profile:
    """The asker. Without COPILOT_USER, or with a user the file doesn't name, there is no team."""
    user = os.environ.get(VARIABLE)
    if not user:
        return Profile()
    path = deployment / "users.yaml"
    known = users(deployment)
    build = f"Run `make graph`, then restart this server, or unset {VARIABLE}."
    if not context.GRAPH.exists():
        raise ProfileError(f"There is no knowledge graph at {context.GRAPH}. {build}")
    try:
        with duckdb.connect(str(context.GRAPH), read_only=True) as con:
            teams = team_names(con)
    except duckdb.Error as error:
        raise ProfileError(f"{error}\n{build}") from error
    unknown = [f"{team} ({name})" for name, team in known.items() if team not in teams]
    if unknown:
        raise ProfileError(
            f"Not a team: {', '.join(unknown)}, in {path}. Correct the file, or run `make graph` "
            f"if the graph is old, then restart this server, or unset {VARIABLE}."
        )
    if user not in known:
        print(f"{VARIABLE}: {user!r} is not in {path}, so no team.", file=sys.stderr, flush=True)
    return Profile(user, known.get(user))
