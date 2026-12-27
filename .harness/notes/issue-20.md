# Issue #20: Add metrics-platform's decision records to the graph

## Ajay

## Round 0: implementer

- [for Ajay] At the pin `70671bd`, `docs/adr/` holds 11 records (0001 to 0011), not the 10 the issue counted at `047ce09`. The links are as the issue says: only `net_revenue` and `chargeback_rate` name one (`adr:0008`) among metrics, measures and tables.
- The 1,500-character cut leaves `adr:0008` with its first 1,015 characters: the organisations and geography, not the metric formulas or the chargeback rule, which come later in its "Decision" section. The metric descriptions already state the rule.
- A first paragraph longer than 1,500 characters is cut at 1,500; no record has one.
- Only `ADR-NNNN` is read as naming a record.
