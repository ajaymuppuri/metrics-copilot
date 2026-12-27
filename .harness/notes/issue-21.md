# Issue #21: Glossary for revenue, conversion and org (Phase 1 3/9)

## Ajay

## Round 0: implementer

- On the connected lake at the pin `70671bd`: net and gross billed revenue differ for November 2026, and both experiment metrics come from one query. The org readings do too once split: the three business units' net revenue adds up to the one parent's, so "revenue per org" is three rows or one.
- Each reading's `points_to` is one name. What is particular to a reading is on the term node, as edges have no properties; ADR-0015 puts teams on the `can_mean` edge, so #50 chooses between the node and a new column.
- [for Ajay] Confirm every reading, default, ask-back choice and the `also` words in `deployments/metrics-platform/glossary.yaml`.
