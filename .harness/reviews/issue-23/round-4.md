# Review: issue #23, round 4

Reviewed `83bfc29cd8c50ee323fed5f2a9a847cfa8904851`: only the changes since `825e318`.

## Verdict

**Passed, 0 must-fix. Not an approval yet: that waits for Ajay's OK.** "What is our monthly recurring revenue?" now says it isn't certified instead of asking net or gross. No certified name, label or synonym is affected. Two suggestions: some common wordings are still missing, and a mixed question can lose the glossary terms.

## Change map

| File | What changed since round 3 |
|---|---|
| `deployments/metrics-platform/glossary.yaml` | 7 uncertified metrics, 5 of them with an abbreviation |
| `packages/copilot/ingest/glossary.py` | Reads them as `uncertified` nodes; stops the build if a certified metric has the wording |
| `packages/copilot/graph.py` | Hands the glossary the whole nodes, not only their ids |
| `packages/copilot/context.py` | Such a name takes its words and comes back in `not_certified` with its own message; new no-match wording |
| `test_context_lake.py`, `tests/test_graph.py` | 9 more test cases, one changed for the new wording |
| `docs/README.md`, ADR-0027 | How to add an entry, why it is in the glossary, what it doesn't catch |

## Flow

```mermaid
flowchart TD
  G["glossary.yaml: uncertified (new)"] --> B{"a certified metric has the wording? (new)"}
  B -->|yes| F[build fails]
  B -->|no| N["uncertified node (new)"]
  Q[question] --> M[match, longest phrase first]
  N --> M
  M --> U{"names an uncertified metric? (new)"}
  U -->|yes| X["not_certified + message, next to what else matched (new)"]
  U -->|no, and no metric or term| T[terms, 15 metrics, no-match message]
  U -->|no| R[matches, neighbours, glossary]
```

## Tests

| File | Passed | Failed | Skipped |
|---|---|---|---|
| `test_context_lake.py` | 20 | 0 | 0 |
| `tests/test_graph.py` | 9 | 0 | 0 |

Every part of `make test`, run side by side: lint and the README check pass, 383 tests passed, none failed or skipped. References: `19 passed, 0 failed, 1 rule`.

## What I ran

`get_context` at `825e318` and at `83bfc29`, each on its own freshly built graph.

```text
                                                         answers changed, apart from the no-match wording
20 golden questions                                      1: "What was our MRR in November 2026?"
every certified name, label and synonym,
  alone and as "What was <name> by region?" (118)        0
every glossary term and its other words (11)             0
```

```text
question                                 before                     now
What is our monthly recurring revenue?   revenue, ask_back: true    no match, not_certified: monthly recurring revenue
MRR and net revenue                      net_revenue                net_revenue + not_certified
our revenue and our MRR                  revenue, ask_back: true    the same + not_certified
MRR by region                            region, terms, message     region + not_certified
net revenue retention and net revenue    net_revenue                net_revenue + not_certified
gross revenue retention                  gross_billed_revenue       not_certified
What was our net revenue churn?          net_revenue                net_revenue (suggestion 1)
What was our gross revenue churn?        gross_billed_revenue       gross_billed_revenue (suggestion 1)
average revenue per customer             revenue, ask_back: true    the same (suggestion 1)
monthly recurring revenues               revenue, ask_back: true    the same (suggestion 1)
MRR and our income                       terms                      not_certified, no terms (suggestion 2)
```

The build, with one more entry in a copy of the real glossary:

```text
NR, Net revenue, net-revenue   ValueError: '...' is listed as uncertified but names metric net_revenue
Refunds                        ValueError: 'Refunds' is listed as uncertified but names metric refunds
```

**The four PRs together:** #79, #81 (`0df16ab`), #82 and #83 merged locally into `main` (`f654e7e`) in that order: no conflict, every part of `make test` passes (414 tests; references `19 passed, 0 failed, 1 rule`). Over the real server on stdio, the question gives:

```text
{"matches": [], "certified_metrics": [15 names], "message": "`not_certified` holds the metrics the
question names that are not certified. Tell the user that each one isn't a certified metric. Don't
calculate it, and don't use another metric as if it were the same. Answer the rest of the question
as usual.", "not_certified": ["monthly recurring revenue"]}
```

**Is the message clear?** Yes. It says what to tell the user and what not to do, and agrees with the server's rules in #82.

**Is it as simple as it can be?** Yes: one more kind of node, matched by the code that was there. `packages/` names none of these metrics, apart from an example in the judge's prompt and a comment, both older than this change.

**The 141-character line** in `NO_MATCH` passes lint: the repo's ruff rules don't check line length, and the formatter doesn't split strings.

## Acceptance criteria

| Criterion | Evidence |
|---|---|
| The issue's tests pass | ✅ `test_context_lake.py`, 20 passed |
| The PR shows the result and size of the first two questions | ✅ PR description; both sizes are still right (2,156 and 1,131) |
| An uncertified metric is said to be one | ✅ `::test_an_uncertified_metric_is_said_to_be_one`, and "What I ran" |
| The rest of a mixed question is still answered | ✅ `::test_the_rest_of_the_question_is_still_matched`, and "What I ran" |
| The build fails on a certified metric's wording | ✅ `tests/test_graph.py::test_an_uncertified_name_that_a_metric_has_fails_the_build` |

## Findings

- **[suggestion]** `deployments/metrics-platform/glossary.yaml:56`: "net revenue churn" and "gross revenue churn" still give `net_revenue` and `gross_billed_revenue`, although "revenue churn" is listed: "net revenue" has as many words and comes first. "Average revenue per customer" (or "per account"), "revenue retention" and the plural "monthly recurring revenues" still ask back net or gross. List them too. ADR-0027 says that only listed names are caught, so this doesn't block.
- **[suggestion]** `packages/copilot/context.py:131`: "MRR and our income" no longer gets the terms, so nothing leads Claude from "income" to the net or gross question, as round 3 made it do. Keeping `terms`, with a sentence that they are for the other words of the question, would fix it. Rare, so fine to leave.
- The PR description still says 371 tests (now 383) and that it is stacked on #78, which is merged.

## Not checked

What a real Claude answers (#27).
