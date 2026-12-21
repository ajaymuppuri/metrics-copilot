# ADR-0008: A lightweight knowledge graph in DuckDB

- **Status:** Accepted
- **Date:** 2026-12-21

## Context

The podcast argued for a knowledge graph on top of the semantic layer and architecture, so the agent sees how pieces connect (metric → measure → table → column → ADR). The graph should start small and grow to more sources (code, events, telemetry, query logs).

## Decision

Store the graph in DuckDB as generic `nodes` and `edges` tables, each row tagged with a `source_type`. Phase 1 ingests only the data layer: the dbt manifest, MetricFlow definitions and metrics-platform's ADRs. A `get_context` tool returns the relevant slice for a question. Later sources are new ingesters writing the same schema (Phase 4).

## Alternatives considered

- **Neo4j or another graph database.** Better graph queries, but another service to run, while the graph is small and the rest of the stack is DuckDB.

## Consequences

- Graph queries are plain SQL (recursive CTEs where needed); good enough at this size.
- The schema must stay generic so new sources don't need migrations.
- Pruning (Phase 3) works on nodes and edges, measured by evals.
