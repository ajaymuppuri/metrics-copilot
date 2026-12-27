# Review: issue #23, round 1

Reviewed `48a640b9627fd6732cb362986b089b4720dd8071`: only what #79 adds on top of #78.

## Verdict

**Changes needed: 2 must-fix.** The tool does what the issue asks, and its size and code are reasonable. But on the wordings of our own golden evals it twice tells Claude something wrong: that nothing certified covers a question which a certified metric answers, and that it should ask back when the question already says "net revenue". Both fixes are one or two lines.

## Change map

| File | What it does now |
|---|---|
| `packages/copilot/context.py` | New. Matches the question's words against the graph; returns matches, neighbours, glossary entries |
| `packages/copilot/server.py` | Offers `get_context` after the platform's five tools and answers it itself |
| `deployments/metrics-platform/tests/test_context_lake.py` | New. The issue's questions on the real graph |
| `tests/test_copilot.py`, `test_copilot_lake.py` | The sixth tool; the error without a graph |
| `docs/claude-setup.md`, ADR-0027, index | The tool list, `make graph`, why only part of a decision record is returned |

## Flow

```mermaid
flowchart TD
  Q["get_context(question) (new)"] --> G{graph file there?}
  G -->|no| E["error: run make graph"]
  G -->|yes| W["match whole words, longest phrase first"]
  W --> N{metric or term named?}
  N -->|no| L["15 metric names + 'Nothing certified covers this' (must-fix 1)"]
  N -->|yes| R["top 5 matches + neighbours, at most 20 nodes"]
  R --> T["glossary entry of each matched term, with ask_back (must-fix 2)"]
  T --> J[JSON]
  L --> J
```

## Tests

| File | Passed | Failed | Skipped |
|---|---|---|---|
| `tests/test_copilot.py` | 4 | 0 | 0 |
| `deployments/metrics-platform/tests/test_context_lake.py` | 11 | 0 | 0 |
| `deployments/metrics-platform/tests/test_copilot_lake.py` | 2 | 0 | 0 |

`ruff check` passes, and CI is green. I ran only these files; the coordinator reports a full `make test` pass on this commit (371, references 19 and 1 rule).

## What I ran

`get_context` on the graph of the connected lake's checkout, with all 20 golden questions and about 30 of my own.

### Golden questions that go wrong

```text
How many chargebacks were opened in November 2026?                    no match, "Nothing certified covers this question"
How did the pricing button text test do among visitors who ...        no match, same message
Were any visitors left out of the results of the pricing button ...   no match, same message
... how many visitors did each version get, and how many ... trial?   no match, same message
... is "try it free" beating the control?                             no match, same message

How did our net revenue in November 2026 split across sales regions?  net_revenue + term revenue with ask_back: true

How much did we bill on each plan tier ..., before discounts and refunds?   discounts, refunds, plan tier (not gross_billed_revenue)
How much did chargebacks ... cost us in fees, ... out of net revenue?       net_revenue, card_payments (not chargeback_fees)
```

The other 12 are right: the metric that answers is matched, or, for active customers, churn and MRR, the "nothing certified" message is true.

### Other wordings

```text
What are MRR and refunds?          refunds only; nothing about MRR
net revenue retention              net_revenue
revenues per country               no match, "Nothing certified covers this question"
How did the sales team do on refunds?   refunds + term revenue with ask_back: true
gross revenue                      gross_billed_revenue
A/B test results                   experiment_conversion_rate
```

### The decision record excerpt

Only `net_revenue` and `chargeback_rate` link to a record (ADR-0008, 7,258 characters). I compared the whole record with the excerpts (584 and 411 characters). No dropped line changes either number: the exchange rate rule is in the metric's own description. The dating of chargeback fees is dropped, as ADR-0027 says.

## Acceptance criteria

| Criterion | | Evidence |
|---|---|---|
| "What was NR last week?" | ✅ | `test_an_abbreviation_leads_to_the_metric_its_table_and_its_record` |
| "What was our revenue?" | ✅ | `test_revenue_is_asked_back_with_both_readings` |
| "Is the A/B test winning?" | ✅ | `test_an_a_b_test` |
| Churn rate, MRR, empty question | ✅ | `test_no_match_names_every_certified_metric` |
| Every metric: at most 20 nodes, `truncated`, repeatable | ✅ | `test_naming_every_metric_stays_small_and_the_same` |
| Full result and size of the first two questions | ✅ | The PR description; I got the same sizes to within 30 characters |

The three differences from the issue are fine: the excerpt, no time dimensions, and the message when only a dimension is named.

## Findings

**Must-fix**

1. `packages/copilot/context.py:15`, `NO_MATCH`. The tool only knows that no name or synonym is in the question, yet it says "Nothing certified covers this question". That is false for 5 of the 20 golden questions, and Claude is told to call this tool first, so it can refuse what it should answer. The issue asked for this message, but the golden wordings show that it is wrong. Say only what is known, for example: "The question names no metric or glossary term by a name the graph knows. If one of `certified_metrics` still answers it, use that. If none does, nothing certified covers it: say so." Add a test with one of these questions.
2. `packages/copilot/context.py:113`. "Net revenue ... across sales regions" also matches the term revenue through "sales", so Claude gets `ask_back: true` for a question that says which revenue it means (rule 4; the golden eval expects an answer). Drop a term when one of its readings is matched itself, right after `named = _matches(...)`:
   `named = [n for n in named if not set(edges.get((n, "can_mean"), [])) & set(named)]`
   I tried it on a copy: only this golden question changes, and "What was our revenue?" still asks back. Add the question as a test.

**Suggestions**

3. `packages/copilot/server.py:46`. When something matches, nothing says that the rest of the question wasn't recognised: "MRR and refunds" gives refunds only, and "how much did we bill ... before discounts and refunds" gives those two and not gross billed revenue. One sentence in the tool description would do: "It matches names and synonyms only, so a metric the question means can be missing: check `list_metrics`."
4. `deployments/metrics-platform/glossary.yaml:3` (from #78). "revenues" isn't in `also`, so "revenues per country" matches nothing.

## Not checked

- No real Claude used the tool (that is #27), so how it reacts to these messages is my judgement.
- Claude Desktop and macOS.
