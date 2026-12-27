# Review: issue #23, round 3

Reviewed `10e8b34ffdede7e16ace99f45dcf8396b955647b`: only the changes since round 2 (`4580f56`).

## Verdict

**Passed, 0 must-fix. Not an approval yet: that waits for Ajay's OK.** A word nobody listed now leads Claude to the glossary's terms, and "churn" and "MRR" still get no metric. One suggestion on the message.

## Change map

| File | What changed since round 2 |
|---|---|
| `packages/copilot/context.py` | When no metric or term matches, the answer also has `terms`, and the message says when to call again with one |
| `test_context_lake.py` | "What was our income in November 2026?" as a test |
| `tests/test_recording.py`, `.harness/reviews/pr-80/` | From `main` (#80); the merge has no edits of its own |

## Flow

```mermaid
flowchart TD
  Q[question] --> N{names a metric or term?}
  N -->|yes| R[matches, neighbours, glossary]
  N -->|no| T["terms (new) + 15 metrics + message"]
  T -->|"a word means the same as a term (new)"| A[call again with the term] --> R
  T -->|a metric in the list fits| U[use it]
  T -->|nothing fits| X[say no certified metric covers it]
```

## Tests

| File | Passed | Failed | Skipped |
|---|---|---|---|
| `test_context_lake.py` | 14 | 0 | 0 |
| `test_copilot_lake.py` | 2 | 0 | 0 |
| `tests/test_copilot.py` | 4 | 0 | 0 |
| `tests/test_recording.py` | 14 | 0 | 0 |

Every part of `make test`, run side by side: lint and the README check pass, 374 tests passed, none failed or skipped. References: `19 passed, 0 failed, 1 rule`.

## What I ran

`get_context` before and after, on a freshly built graph, with the 20 golden questions and 26 of my own. Only the no-match answers differ, and only by `terms` and the new sentence.

```text
question                               matches                 ask_back   characters
What was our income in November 2026?  none, with terms        -          585 -> 717
churn / MRR / ARR / LTV / empty        none, with terms        -          585 -> 717
churn by region                        dimension, with terms   -          694 -> 826
revenue (the second call)              term:revenue            true       1131, unchanged
What was our net income?               none, with terms        -          585 -> 717
What was our net revenue?              net_revenue             -          2156, unchanged
income and refunds                     refunds, no terms       -          550, unchanged
```

717 characters is about 180 tokens, 33 more than before (at 4 characters a token).

"churn" answers `matches: []`, `terms: ["conversion", "org", "revenue"]`, the 15 metrics and:

```text
The question names no metric or glossary term as this server knows them. If a word in it means the
same as one of `terms`, call get_context again with that term. `certified_metrics` lists every
metric there is: use one if it fits. If none does, no certified metric covers the question: say so,
and don't calculate one.
```

## Acceptance criteria

| Criterion | Evidence |
|---|---|
| The issue's tests pass | ✅ `test_context_lake.py`, 14 passed |
| The PR shows the result and size of the first two questions | ✅ PR description; both sizes are still right (2,156 and 1,131) |
| An unlisted word leads to the terms (Ajay's question on #78) | ✅ `test_context_lake.py::test_an_unknown_word_leads_to_the_terms` |
| A question with no match gets no invented metric | ✅ `::test_no_match_names_every_certified_metric`, and "What I ran" |

## Findings

- **[suggestion]** `packages/copilot/context.py:17`: "call again with that term" can lose the rest of the question. For "What was our net income?", calling with `revenue` asks back net or gross, though the user said net. "What was our net revenue?" gives `net_revenue` straight away. Say "ask again with that term in its place".
- The PR description still says the no-match answer "says nothing certified covers it". It now lists the terms too.

## Not checked

Whether a real Claude makes the second call, and doesn't take "MRR" for "revenue" (#27).
