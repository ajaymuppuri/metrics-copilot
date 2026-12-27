# Issue #19: Knowledge graph from dbt and MetricFlow (Phase 1 1/9)

## Ajay

## Round 0: implementer

- The issue's counts hold at the pin `70671bd`: 15 metrics (11 revenue, 4 experiment), 16 measures (13 + 3), 3 tables, 6 and 2 metrics used by `net_revenue` and `chargeback_rate`.
- "Depends on #18" was waived: Ajay moved the full baseline to later.
- `has_dimension` is what every measure behind a metric shares. MetricFlow joins between semantic models aren't followed: there are none today.
- The time dimensions `revenue__event_date` and `experiment_visitor__first_exposure_date` are nodes, though metrics-platform doesn't list them (`metric_time` stands for them).
- `uses_measure` is only on simple metrics; derived and ratio metrics reach measures through `uses_metric`.
- [for Ajay] Column nodes come from dbt's manifest, which holds only the columns in metrics-platform's YAML. `core_metrics.daily_revenue` lists 17 of its 31 columns: the `*_local` amounts, `invoice_lines`, `purchases`, `card_payments` and the `chargebacks_*` counts are missing. #25 (column descriptions) would have to add them to the YAML.

## Round 1: reviewer

- The 122 `has_dimension` pairs match metrics-platform's `list_dimensions()`, except that it lists `metric_time__day` where the graph has `revenue__event_date` and `experiment_visitor__first_exposure_date`. Queries accept both names; #23 may want to show `metric_time`.
- A dimension defined by an SQL expression would fail the build, as no column has that name. There are none today.

## Round 2: reviewer

- Removing any kind of link I tried from `ingest/dbt.py` now fails a test.
