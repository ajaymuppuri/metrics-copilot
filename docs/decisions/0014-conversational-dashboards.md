# ADR-0014: Build dashboards by asking for them

- **Status:** Proposed (not accepted, not scheduled)
- **Date:** 2026-12-22

## Context

Ajay wants this to grow into an end-to-end analytics product. One idea: instead of building a dashboard in a BI tool, a user describes it in the conversation and the tool builds it by querying the metrics.

Part of this may need nothing new. Asked for "a weekly net revenue dashboard by country", Claude can call the MCP server's metric tools and draw the charts as an artifact. That suits a one-off view, but its numbers are a snapshot, and nothing is saved that can be re-run.

Replacing a BI tool also needs saved dashboards that refresh, and a place to view them. That would revisit [ADR-0006](0006-interface-claude-plus-mcp.md), which made Claude the only interface and dropped a custom app.

## Decision

Nothing is decided yet. This records the proposed design so it can be accepted, changed or rejected later:

- **Save a dashboard as a spec, not as data.** The spec lists, per tile, the certified metric (or SQL), filters, time grain and chart type. Opening the dashboard re-runs its queries, so it is as fresh as the lake.
- **Apply the same rules to every tile, enforced in the server.** A tile uses a certified metric, or read-only SQL on the three `core_metrics` tables, labelled *uncertified* ([ADR-0004](0004-never-invent-metrics.md), [ADR-0005](0005-sql-scope-core-metrics.md)). Every tile cites its source ([ADR-0003](0003-ambiguity-and-citation.md)).
- **Start only after governed SQL (Phase 2) works.** A dashboard is only as trustworthy as the queries behind it.

## Alternatives considered

Where a saved dashboard is viewed is open:

- **Claude artifacts that call the MCP server when they load.** Stays closest to ADR-0006, with no app to run. Needs checking: whether an artifact can reach this server, and how it can be shared.
- **A light dashboard viewer served by this repo.** Probably easier to share at work, but it is a custom app to build, host and secure, so it would partly undo ADR-0006.

Other approaches:

- **One-off artifacts only.** Almost no work, but they are snapshots, so they don't replace a BI tool.
- **An existing BI tool on top of the metrics.** Not explored. It is what this idea aims to replace, but is worth comparing before building a viewer.

## Consequences

- While this is proposed, ADR-0006 stands unchanged: Claude is the interface, and nobody should build a viewer or dashboard storage.
- Accepting it means choosing where dashboards are viewed. If that is a viewer, the accepted ADR must say which part of ADR-0006 it supersedes; the chat itself would stay in Claude.
- Still to decide then: where specs are stored (never the lake, which this repo only reads), who can see and edit them, what happens when a metric a spec uses changes, and which evals cover dashboards.
