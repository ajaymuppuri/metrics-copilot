# Issue #21: Glossary for revenue, conversion and org (Phase 1 3/9)

## Ajay

## Round 0: implementer

- On the connected lake at the pin `70671bd`: net and gross billed revenue differ for November 2026, and both experiment metrics come from one query. The org readings do too once split: the three business units' net revenue adds up to the one parent's, so "revenue per org" is three rows or one.
- Each reading's `points_to` is one name. What is particular to a reading is on the term node, as edges have no properties; ADR-0015 puts teams on the `can_mean` edge, so #50 chooses between the node and a new column.
- [for Ajay] Confirm every reading, default, ask-back choice and the `also` words in `deployments/metrics-platform/glossary.yaml`.

## Round 1: reviewer

- Passed with five suggestions. The meanings were checked against metrics-platform's YAML and November 2026 on the lake.
- [for Ajay] Two meanings are true but leave something out: net revenue doesn't subtract chargeback fees, and conversions leave out visitors who saw more than one variant.

## Round 2: reviewer

- Passed: all five suggestions are applied. The PR description still names ADR-0027; it is 0026.
- [for Ajay] Your confirmation of the definitions is the only thing left.
