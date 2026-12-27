# Review: issue #48, round 2

Reviewed `666672ac3ecf69a25590549506cf251b8aa20430`: only the merge of #79 since round 1 (`8a97e48`).

## Verdict

**Passed, 0 must-fix. Not an approval yet: that waits for Ajay's OK.** The merge has no edits of its own (`git show --remerge-diff` is empty), and teams and the new no-match answer work together.

## Change map

| File | What changed since round 1 |
|---|---|
| `context.py`, `test_context_lake.py`, `tests/test_recording.py` | As in #79, which has its own review |

## Tests

| File | Passed | Failed | Skipped |
|---|---|---|---|
| `test_graph_lake.py` | 9 | 0 | 0 |
| `tests/test_graph.py` | 8 | 0 | 0 |
| `test_context_lake.py` | 14 | 0 | 0 |

Every part of `make test`, run side by side: lint and the README check pass, 377 tests passed, none failed or skipped. References: `19 passed, 0 failed, 1 rule`.

## What I ran

```text
graph:                  4 team nodes and 15 owned_by edges more than #79, every other count the same
get_context, 46 questions (the 20 golden ones among them):  the same answers as #79
"How did the finance team do?":  no match, with the terms and the 15 metrics; no team in `terms`
the real server over stdio:  "income" gives the terms, "revenue" asks back, `mrr` is refused
```

## Acceptance criteria

| Criterion | Evidence |
|---|---|
| The values are tested | ✅ `test_graph_lake.py::test_the_teams_and_what_they_own` |
| No list of teams outside tests | ✅ round 1; the merge adds none |

## Findings

None.

## Not checked

Nothing in this change.
