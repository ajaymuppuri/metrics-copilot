# Review: issue #23, round 2

Reviewed `dbde855eff7bdc76b656373ed6850164c7c71dd3`: only the changes since round 1.

## Verdict

**Passed, 0 must-fix. Not an approval yet: that waits for Ajay's OK.** All four findings of round 1 are fixed, and the fixes break nothing else I tried.

CI is red on this commit because of one timing test this PR doesn't touch: `tests/test_recording.py` measured 0.04998 s where it wants 0.05 s. `main` already has the fix (`be3f268`).

## Change map

| File | What changed since round 1 |
|---|---|
| `packages/copilot/context.py` | The no-match message sends Claude to the certified metrics first. A term is dropped when the question names one of its readings |
| `packages/copilot/server.py` | The description says the tool knows names and synonyms only |
| `glossary.yaml` | "revenues" is another word for revenue |
| `test_context_lake.py` | Two golden wordings as tests |

## Flow

```mermaid
flowchart TD
  Q[question] --> W[names, synonyms and terms in it]
  W --> D["drop a term whose reading is also named (new)"]
  D --> N{metric or term left?}
  N -->|no| L["15 metrics: use one if it fits, else say none covers it (new text)"]
  N -->|yes| R[matches, neighbours, glossary]
```

## Tests

| File | Result |
|---|---|
| `tests/test_copilot.py`, `test_context_lake.py`, `test_copilot_lake.py` | 19 passed, 0 failed, 0 skipped |

`ruff check` passes. I didn't run the full `make test`.

## What I ran

`get_context` on a freshly built graph, with the 20 golden questions and 9 of my own.

```text
How many chargebacks were opened in November 2026?        no match, "use one if it fits"
How did our net revenue ... split across sales regions?   net_revenue, no ask-back
What was our revenue in November 2026?                    revenue, ask_back: true (the only golden one)
revenues per country                                      revenue, ask_back: true
What were sales and net revenue?                          net_revenue, no ask-back
revenue and refunds                                       refunds + revenue, ask_back: true
Net revenue by org                                        net_revenue + org, ask_back: false
```

## Acceptance criteria

| Criterion | Evidence |
|---|---|
| The issue's tests pass | ✅ `test_context_lake.py`, 13 passed |
| The PR shows the result and size of the first two questions | ✅ PR description |

## Findings

None.

## Not checked

The full `make test`, and whether a real Claude calls the tool first (#27).
