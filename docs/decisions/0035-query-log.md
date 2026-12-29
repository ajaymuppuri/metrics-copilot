# ADR-0035: Each query behind an answer gets a line in a local file

- **Status:** Accepted
- **Date:** 2026-12-29

## Context

Ajay wants to see the query behind an answer, be sure that it runs in DuckDB, and later see it in a UI. Neither DuckDB nor Claude Desktop keeps the queries: DuckDB's own logging is off by default, and the app's log only names the tool.

## Decision

- The copilot's server adds one line of JSON to `data/queries.jsonl` for each call of `run_sql`, `run_metric_query` and `get_experiment_results`, whether it worked or not. `docs/claude-setup.md` lists the fields.
- **It holds only what the copilot saw.** The engine and its version come from DuckDB itself, for the queries the copilot runs. The platform doesn't report an engine for its own, so there it is null.
- **No rows of a result, and no error texts,** only the number of rows and the error's code. The user, the team and the query are in it, so only the file's owner can read it.
- **The names of the fields stay.** New ones can be added.
- A line that can't be written never costs an answer.

## Alternatives considered

- **DuckDB's own query log.** It would cover `run_sql` only, with the server's own small queries mixed in and without who asked.
- **A table in DuckDB.** Several servers run at once, and only one process at a time can write to a DuckDB file.
- **The server's stderr,** which Claude Desktop keeps. It is mixed with the app's own lines, and other clients drop it.

## Consequences

- It is on one machine and only for the queries of that machine. A UI for several users needs another place.
- The file grows without a limit, by well under a kilobyte for a usual query.
