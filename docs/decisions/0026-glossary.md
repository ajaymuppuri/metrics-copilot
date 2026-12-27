# ADR-0026: A glossary per data platform says what an ambiguous word can mean

- **Status:** Accepted
- **Date:** 2026-12-27

## Context

The copilot should ask back only when readings give different numbers ([ADR-0003](0003-ambiguity-and-citation.md)). For that it has to know which words have several readings. These are business definitions, so Ajay decides them.

## Decision

- A deployment's `glossary.yaml` holds one entry per term: its other words, its readings (each pointing to a certified metric or a dimension), at most one default, whether to ask back, and why ([how to add one](../README.md#adding-a-glossary-term)).
- `make graph` adds a `term` node per entry, holding all of that, and a `can_mean` edge to each metric or dimension. A name the graph doesn't have fails the build.
- The first three:

| Term | Readings | Ask back? |
|---|---|---|
| revenue | `net_revenue`; `gross_billed_revenue` | Yes |
| conversion | `experiment_conversion_rate`; `experiment_conversions` | No: give both |
| org | `revenue__org_id` (business unit, the default); `revenue__parent_org_id` | No: say which was assumed |

## Alternatives considered

- **Synonyms in metrics-platform's metric metadata.** It already lists them, but a synonym names one metric and can't say that a word means two.
- **Readings written into the tool descriptions.** No file or graph step, but every question would carry every term, and nothing would check the names.

## Consequences

- A new or changed reading is a change to the file that Ajay confirms.
- An edge holds no properties, so what is particular to a reading is on the term node. The team readings of [ADR-0015](0015-team-aware-definitions.md) can go there too, or give edges a column.
