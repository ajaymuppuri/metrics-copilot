# Review: issue #21, round 1

Reviewed `a8535caefbd7516aa46559f66fa826cb454887e3`.

## Verdict

**Passed, 0 must-fix. Not an approval yet: that waits for Ajay's OK.**

The code, the format and ADR-0027 are right, and each meaning agrees with metrics-platform's definitions. There are five small suggestions. Ajay still has to confirm the readings, defaults and ask-back choices, which he does in the project chat. This review covers only what #78 adds to #77.

## Change map

| File | What it does now |
|---|---|
| `deployments/metrics-platform/glossary.yaml` | New. Three terms: revenue, conversion, org |
| `packages/copilot/ingest/glossary.py` | New. Checks the file; a `term` node per entry and a `can_mean` edge per reading |
| `packages/copilot/graph.py` | Runs it last; `make graph` prints an invalid entry's error without a traceback |
| `tests/test_graph.py` | An unknown name fails, two defaults fail |
| `deployments/metrics-platform/tests/test_graph_lake.py` | The three terms and their exact six links |
| `docs/decisions/0027-glossary.md`, `docs/README.md`, index, `AGENTS.md` | The decision, how to add a term, where the file is |

## Flow

```mermaid
flowchart LR
  G[make graph] --> B[dbt and decision record nodes]
  Y["glossary.yaml (new)"] --> V{"valid entry? (new)"}
  V -->|"no: 1 reading, 2 defaults, unknown field"| F[build fails]
  V -->|yes| T["term node: also, readings, ask_back, why"]
  B --> M["can_mean: metric or dimension of that name"]
  T --> M
  M -->|name not in graph| F
  M -->|found| O[data/context.duckdb]
```

## Tests

| File | Passed | Failed | Skipped |
|---|---|---|---|
| `tests/test_graph.py` | 6 | 0 | 0 |
| `deployments/metrics-platform/tests/test_graph_lake.py` | 8 | 0 | 0 |

`make lint` passes. I ran only these files. The coordinator reports a full `make test` pass on this commit (359, and the references).

## What I ran

`make graph`, on metrics-platform at the pin `70671bd`:

```text
nodes (103)   ... term 3
edges (224)   ... can_mean 6
```

Bad glossary files, given to `build`:

```text
two entries for one term   ConstraintException: Duplicate key "id: term:x"
one reading                ValidationError: List should have at least 2 items
misspelt field             ValidationError: why: Field required
unknown name               GraphError: term:x can_mean mrr: no node mrr
empty file                 TypeError: 'NoneType' object is not iterable
```

All of them stop the build. The first and last do it with a traceback in `make graph`, which is acceptable for a file that Ajay reviews.

### The meanings against metrics-platform

November 2026 on the connected lake, in EUR:

```text
gross 133,661.96 + purchases 2,797.83 - discounts 3,791.98 - credits 53.49
  - refunds 4,658.26 - lost chargebacks 0.00 = 127,956.06 = net_revenue
chargeback_fees 58.11 (not subtracted)

net_revenue by revenue__org_id:         org_a 72,210.24 + org_b 46,321.58 + org_c 9,424.24 = 127,956.06
net_revenue by revenue__parent_org_id:  acme_group 127,956.06

experiment, one query: rate 0.667, conversions 6, visitors 9
```

| Reading | metrics-platform says | Agrees |
|---|---|---|
| Net revenue | Gross billed + purchases - discounts - credits - refunds - lost chargebacks; fees not included | ✅ (fees not mentioned) |
| Gross billed revenue | Invoice lines before discounts | ✅ |
| Conversion rate, number of conversions | Trial within 168 hours (7 days) of first exposure; visitors who saw several variants left out | ✅ (exclusion not mentioned) |
| Business unit | The unit that serves the account | ✅ |
| Parent | The organisation the unit belongs to | ✅ |

## Acceptance criteria

| Criterion | Met | Evidence |
|---|---|---|
| The three terms are in the graph and tested | ✅ | `test_graph_lake.py::test_the_glossary_terms` |
| `term:revenue` can mean exactly the two metrics | ✅ | same test |
| An unknown name fails | ✅ | `test_graph.py::test_a_term_that_points_to_an_unknown_name_fails_the_build` |
| Two defaults on one term fail | ✅ | `test_graph.py::test_two_defaults_on_one_term_fail_the_build` |
| How to add a term is in `docs/README.md` | ✅ | "Adding a glossary term" |
| Ajay has confirmed each reading, default and ask-back choice | Waiting for Ajay | In the project chat, before the merge |

## Findings

No must-fix.

1. **[suggestion]** `deployments/metrics-platform/glossary.yaml:8`: "The money we keep" leaves out that chargeback fees are not subtracted, which metrics-platform's definition says (€58.11 in November 2026). The formula itself is right. Adding "Chargeback fees are not subtracted." would stop Claude telling someone that they are.
2. **[suggestion]** `deployments/metrics-platform/glossary.yaml:24`: Both conversion readings leave out that visitors who saw more than one variant are not counted. `experiment_conversions` says so in metrics-platform. Half a sentence would do, for example "among visitors who saw only one variant".
3. **[suggestion]** `deployments/metrics-platform/tests/test_graph_lake.py:109`: No test checks what the term nodes hold. If `ask_back`, `default` or `also` were dropped from `properties`, every test would still pass, yet #23 needs them to decide whether to ask. One assertion on `term:org` would cover it: `ask_back` false, and the default on `revenue__org_id`.
4. **[suggestion]** `docs/decisions/0027-glossary.md:1`: The index goes from 0025 to 0027, and no branch has a 0026. `AGENTS.md` asks for the next number: use 0026, unless it is reserved for another open change.
5. **[suggestion]** `packages/copilot/graph.py:44`: This docstring line is over 100 characters, the repo's line length (ruff doesn't check it here). Break it after `` `terms` ``.

## Not checked

- The full `make test`, by me.
- How Claude uses the terms: nothing serves the graph until #23.
- Whether these are the words and choices the business wants: that is Ajay's to confirm.
