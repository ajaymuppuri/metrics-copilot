# metrics-platform summary

What [ajaymuppuri/metrics-platform](https://github.com/ajaymuppuri/metrics-platform) contains, first checked on 2026-12-21 (commit `e0fe005`); the `core_metrics` tables and `plan_tier` were checked again on 2026-12-28 (`2b4791f`), and the product tables on 2026-12-31 (`ae45801`). This repo builds on it and does not edit it. If something here looks out of date, check that repo's `docs/DESIGN.md` and `docs/adr/` and update this file. Evals run against one pinned commit, and a weekly pull request here shows what changed since ([ADR-0016](../decisions/0016-deployment-folder-and-eval-sync.md)).

## The pinned version and the lake

This repo connects to the lake metrics-platform builds and never builds or copies one ([ADR-0017](../decisions/0017-connect-never-replicate.md)). [`deployments/metrics-platform/source.yaml`](../../deployments/metrics-platform/source.yaml) names the pinned commit (the only place it is written), the checkout (`../metrics-platform`, or `METRICS_PLATFORM_DIR`), the lake's folder in it (`data`) and the tables Claude may read. Queries run with the checkout's own Python and `MetricsService`, through `packages/evals/platform.py`. In CI, `make platform` clones the pinned commit and runs metrics-platform's `make install` and `make lake`, with the make variables in `lake_vars`. `EXPERIMENTS=sample` adds metrics-platform's hand-worked experiment (`pricing_button_text`, 1-9 November 2026), because the exposures otherwise come from another app; the experiment evals need it, in your own checkout too ([metrics-platform ADR-0009](https://github.com/ajaymuppuri/metrics-platform/blob/main/docs/adr/0009-experiment-results.md)). `STORY=all` adds releases of the product and changes some data after them, for the investigation evals ([ADR-0040](../decisions/0040-linking-product-to-revenue.md), [ADR-0042](../decisions/0042-history-from-july-with-messy-data.md)). A lake made without it, or before the product tables, has to be made again with `make lake-reset`. The generated revenue history starts on 1 July 2026 and ends on the day the lake is built, so its numbers depend on that day.

The pin moves only by a pull request. Every Monday, or with "Run workflow", `.github/workflows/platform-sync.yml` runs `make platform-diff`, which builds the pinned and the newest commit and reports the evals affected and what changed in the definitions, columns, descriptions and decision records. A new commit becomes a pull request from `sync/metrics-platform` with that report ([how to handle it](../../AGENTS.md#when-metrics-platform-changes-the-sync-pull-request)).

## Domain

Synthetic **B2B SaaS billing** for a group of organisations (Acme Group with orgs A, B and C), in EUR, USD and INR, converted to EUR at each day's FX rate. Plus **A/B experiments**: exposures from an assignments app, conversions to trial starts. Plus **product use**: page views, clicks and releases. Data comes from a fixed seed, so numbers are reproducible.

## Stack

DuckLake on DuckDB (SQLite catalog, one writer at a time), dbt-core with microbatch daily partitions, Dagster for orchestration, MetricFlow for metric definitions, a FastAPI Metrics API, an MCP server, and an optional ClickHouse copy. Fully local; DuckDB pinned to the 1.5 line for MetricFlow.

## Layers

`raw` → `base` → `core_metrics` → `presentation`, each reading only the one before.

- `core_metrics` tables: `revenue_events` (one row per revenue event, 17 columns, ten event types), `daily_revenue` (daily rollup, 30 columns; the semantic model for revenue metrics), `experiment_visitors` (one row per visitor and experiment, 8 columns; the semantic model for experiment metrics), `product_events` (one row per page view or click, 12 columns; the semantic model for product metrics), `product_changes` (one row per release, 6 columns), `subscription_days` (one row per subscription and day, 13 columns; the semantic model for ARR, closed to SQL here), and the MetricFlow time spine.
- `presentation.daily_revenue`: a report shape, no new logic.

## Certified metrics (18)

All marked `certified: true` with an owner and synonyms in their YAML. The owner is a team (`finance`, `growth`, `product` or `sales`) from the dbt `groups` in `dbt/models/_teams.yml` since [metrics-platform#75](https://github.com/ajaymuppuri/metrics-platform/issues/75), commit `047ce09` ([ADR-0015](../decisions/0015-team-aware-definitions.md)). `make graph` reads the groups (as `team` nodes) and each metric's owner (as an `owned_by` edge) into the knowledge graph, and fails on an owner that isn't a team or a manifest without groups; this repo keeps no list of teams of its own.

- Revenue (on `daily_revenue`, EUR): `gross_billed_revenue`, `purchases_revenue`, `discounts`, `credits`, `refunds`, `lost_chargebacks`, `chargeback_fees`, `net_revenue` (gross billed + purchases − discounts − credits − refunds − lost chargebacks; chargeback fees excluded), `card_payments`, `chargebacks_opened`, `chargeback_rate`.
- Experiments (on `experiment_visitors`): `experiment_visitors`, `experiment_conversions`, `experiment_conversion_rate`, `experiment_excluded_visitors`.
- Product (on `product_events`): `product_page_views`, `product_clicks`.
- Subscriptions (on `subscription_days`): `annual_recurring_revenue`, a level at list price.

Revenue dimensions include org, parent org, country, region, currency, plan tier, billing interval and payment method. The product metrics share org, country, region and plan tier with them, with the same values, and have page and element.

Earlier project notes and epic #1 said 14; the YAML held 15 before the product metrics.

## Semantics that make good eval traps

- **Chargebacks are dated to the original card payment's date**, not the day the dispute arrived, so `chargeback_rate` is per payment day (metrics-platform ADR-0008).
- A card payment that is **refunded and then lost in a chargeback subtracts twice** from net revenue (ADR-0008).
- Late refunds (up to 14 days) and credits (up to 7) change past days.
- Experiments use a **168-hour conversion window**, and visitors exposed to more than one variant are **excluded** (ADR-0009). Recent days have open windows.
- `plan_tier` is **not one thing**: for an invoice line and its discount, the tier of the invoiced subscription; for every other event, of the account's subscription active on the event date, `none` if there was none. Only a late rebuild of an old day gives its invoice lines the current plan (ADR-0008).

## MCP server (5 tools)

`list_metrics(search?)`, `describe_metric(name)`, `compile_metric_query(...)`, `run_metric_query(...)`, `get_experiment_results(experiment, start?, end?)`. They call the Metrics API's service in-process. All SQL comes from MetricFlow: **Claude never writes free-form SQL against the lake** there. Setup for Claude Desktop and Claude Code is in its `docs/claude-setup.md`.

## Gaps this project works around

- No column descriptions in `raw` and `base`. Every column of the `core_metrics` tables Claude may read has one since [metrics-platform#84](https://github.com/ajaymuppuri/metrics-platform/pull/84); `make graph` reads them, and `get_context` gives a dimension's column with it.
- No customer metrics, and of subscriptions only ARR (no MRR, churn or active accounts). These must not be invented here ([ADR-0004](../decisions/0004-never-invent-metrics.md)).
- `revenue_events` has no semantic model, so event-level questions can't be answered with a metric. This is what the governed SQL fallback is for ([ADR-0005](../decisions/0005-sql-scope-core-metrics.md)).
- No free-form SQL path. This repo adds one, in its own server, limited to `core_metrics`.
