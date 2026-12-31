# ADR-0027: `get_context` gives only the lines of a decision record that mention the match

- **Status:** Accepted
- **Date:** 2026-12-27

## Context

The graph holds the whole "Decision" section of each of metrics-platform's records, and the one behind `net_revenue` is several thousand characters, mostly about organisations, currencies and source tables. `get_context` should give Claude just enough ([ADR-0008](0008-knowledge-graph.md)). What matters for net revenue, its formula and how a lost chargeback is dated, comes after most of that.

## Decision

- Of a record, `get_context` returns the paragraphs and list items that mention a matched metric it explains, by its name, label or synonyms. If none does, only the title.
- Every other node is its id, name and description. The graph's other properties are left out.
- A dimension brings its table column along, whose description says how the value is set ([#25](https://github.com/ajaymuppuri/metrics-copilot/issues/25)). A table comes without its columns: there are up to 30.
- Time dimensions are not matched: a query takes `metric_time` for them, and the graph holds them under other names.
- **Added on 2026-12-31:** several tables can have a breakdown of the same name, such as region. If the question names a metric that has it, only that metric's is matched. In `moved_by` stand the metrics that can move the named one ([ADR-0040](0040-linking-product-to-revenue.md)).
- The glossary also names well-known metrics the platform doesn't certify. Such a name takes its words, so "monthly recurring revenue" doesn't match the term revenue, and the result holds it in `not_certified` with a message to say so and not to calculate it.

## Alternatives considered

- **The whole section.** Simplest, but it is most of the result and mostly about other things.
- **The first N characters.** Cuts off the formula and the chargeback rule.
- **The subsection with a heading such as "Metrics".** Relies on how one repo writes its records.
- **A short summary kept in the graph or the glossary.** Someone would have to write it and keep it true.
- **Uncertified names: a sentence in the term "revenue" or in the tool's instructions.** Claude would still be told to ask net or gross, and would have to spot the metric itself. A list in the code would name one platform's gaps in `packages/`.

## Consequences

- A rule that doesn't name the metric is not returned, such as how chargeback fees are dated on a question about net revenue. `describe_metric` still gives the metric's definition.
- Only listed names are caught: another written-out name that holds a term or a metric's name still matches it. The build fails if the platform later certifies a listed wording, and the entry is then removed.
- A metric with a common word as its name, such as `refunds`, would pick up many lines of a record that explains it. None does today.
