# Issue #20: Add metrics-platform's decision records to the graph

## Ajay

## Round 0: implementer

- [for Ajay] At the pin `70671bd`, `docs/adr/` holds 11 records (0001 to 0011), not the 10 the issue counted at `047ce09`. The links are as the issue says: only `net_revenue` and `chargeback_rate` name one (`adr:0008`) among metrics, measures and tables.
- The issue's 1,500-character cut is gone: it left `adr:0008` without the metric formulas and the chargeback rule, the reason for linking records. The node holds the whole "Decision" section; `get_context` (#23) decides how much Claude gets.
- Only `ADR-NNNN` is read as naming a record.

## Round 1: reviewer

- Passed with no findings. Only the targeted tests were run.
- [for Ajay] No experiment metric links to ADR-0009, because metrics-platform names it only in a YAML comment. If Claude should explain the experiment rules from it, metrics-platform has to name it in those descriptions.
- `adr:0008` (7,258 characters) and `adr:0009` (9,158) are long, so #23 has to pick a part of them.
