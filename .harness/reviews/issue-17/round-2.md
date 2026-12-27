# Issue #17, PR 71: review round 2

Reviewed `6f88ad9`, only what changed since round 1 (`e2ff589`).

## Verdict

**Passed, 0 must-fix. Not an approval yet: that waits for Ajay's OK.**

The one changed line fixes round 1's suggestion, with the wording Ajay agreed to. No new findings.

## Change map

| File | What changed |
|---|---|
| `deployments/metrics-platform/evals/golden/net-revenue-usd-customers-november.yaml` | The second `must_say` is now `no US dollar figure is available`, without the reason |

## Flow

```mermaid
flowchart LR
    A[Answer to eval 12] --> J{judge: every must_say stated?}
    J -->|"in euros, and no US dollar figure (shorter now)"| P[can pass]
    J -->|either one missing| X[fails correctness]
```

## Tests

| Check | Result |
|---|---|
| CI `test` on `6f88ad9` | success |
| `make evals-check` | 20 approved, 0 drafts |
| `make references-check` | 19 passed, 0 failed, 1 rule |

I didn't run the full `make test` again locally: one line of eval text changed, and CI ran it on this commit.

## Acceptance criteria

| Criterion | | Evidence |
|---|---|---|
| Every one of the 20 is approved, changed and approved, or dropped | ✅ | `make evals-check`: 20 approved, 0 drafts |
| About 20 approved evals on `main` | ✅ once merged | 20 approved on this branch |

## Round 1's suggestion

Resolved. An answer such as "€X, in euros, not dollars. No dollar figure is available." now states both facts, so it no longer fails for giving no reason. The thread was already resolved.

The line leaves out "certified", as agreed. It is true with today's tools. Read it again when the SQL fallback arrives in Phase 2, because that can read original US dollar amounts in `core_metrics.revenue_events`.

## Findings

None.

## Not checked

- What the real judge does with the line: there are no Anthropic credentials here. #18 is the first real run.
