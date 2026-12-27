"""The teams of the knowledge graph (ADR-0015). Whatever needs the list reads it here."""

import duckdb


def team_names(connection: duckdb.DuckDBPyConnection) -> list[str]:
    """The names of the teams in the graph `connection` reads, A to Z. During a build, give it
    the new graph's connection.
    """
    rows = connection.execute("SELECT name FROM nodes WHERE kind = 'team' ORDER BY name")
    return [name for (name,) in rows.fetchall()]
