# Issue #48: Teams and metric owners in the graph (Phase 1 teams 1/5)

## Ajay

## Round 0: implementer

- Expected values, by hand from metrics-platform at the pin (70671bd). `_teams.yml` groups: finance, growth, product, sales (4). `meta.owner` in `_daily_revenue.yml`: finance on card_payments, chargeback_fees, chargeback_rate, chargebacks_opened, credits, lost_chargebacks, net_revenue, refunds (8); sales on discounts, gross_billed_revenue, purchases_revenue (3). `_experiment_visitors.yml`: growth on the 4 experiment metrics. 8 + 3 + 4 = 15 `owned_by` edges, none for product. They match the issue.
- A metric with no `meta.owner` fails the build too (as `team:None`): no owner isn't a team.
- An unknown owner is caught by the graph's existing broken-edge check, whose message names the metric.
- `get_context` gave the same results on the graph before and after, for the golden evals' questions and every metric, term and dimension name.

## Round 1: reviewer

- No findings. A metric without an owner does fail the build; I tried it, there is no test of its own.
- It merges with #82 without conflicts (tried without writing a merge).

## Round 2: reviewer

- No findings. The merge of #79 has no edits of its own, and `get_context` answers 46 questions the same with and without the teams in the graph.
