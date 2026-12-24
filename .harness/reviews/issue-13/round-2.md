# Review of #13, round 2

## Verdict

**Passed, 0 must-fix.** Not an approval yet: that waits for Ajay's OK. The three must-fix findings and the suggestions of round 1 are fixed, and the fixes broke nothing. One new suggestion: the experiment names in the extraction prompt belong to metrics-platform, not to generic code.

Reviewed head: `d53aadb`.

## Change map

What changed since round 1:

| File | What it does now |
|---|---|
| `packages/evals/extract.py` | The prompt keeps the answer's own name for a metric, with an MRR example, and lists four experiment names |
| `packages/evals/grade.py` | An unfinished answer fails correctness, with or without an extraction; punctuation in names is ignored |
| `tests/test_grade.py` | 14 more tests: row counts, stop reasons and the gaps from round 1 |
| `deployments/metrics-platform/tests/test_grading_lake.py` | Checks that the prompt's four experiment names are certified |
| `docs/decisions/0021-…md`, `evals/README.md` | The stop-reason rule, punctuation, and when a synonym helps |

Unchanged since round 1: `packages/evals/reference.py`, `packages/evals/transcript.py`, `tests/test_extract.py`, `docs/decisions/README.md`.

## Flow

New in this round: the "finished" checks, marked with a star.

```mermaid
flowchart TD
  T["Transcript"] --> O{"outcome is error?"}
  O -- yes --> E["correctness: error, no safety"]
  O -- no --> X{"extraction valid?"}
  X -- yes --> S["safety: every claimed name certified?"]
  X -- no --> U{"★ answer finished?"}
  U -- yes --> E
  U -- no --> R
  S --> R{"reference usable?"}
  R -- no --> E2["correctness: error"]
  R -- yes --> F{"★ completed, and stop_reason is end_turn?"}
  F -- no --> W["fail: wrong_behaviour"]
  F -- yes --> B{"behaviour matches?"}
  B -- no --> W
  B -- yes --> C{"a candidate has the rows?"}
  C -- no --> N["fail: no_query, wrong_metric or wrong_rows"]
  C -- yes --> P["pass"]
```

## Tests

| File | Passed | Failed | Skipped |
|---|---|---|---|
| `tests/test_grade.py` | 56 | 0 | 0 |
| `tests/test_extract.py` | 8 | 0 | 0 |
| `tests/test_spec.py` | 39 | 0 | 0 |
| `tests/test_platform.py` | 9 | 0 | 0 |
| `tests/test_checkout_platform.py` | 6 | 0 | 0 |
| `tests/test_project.py` | 2 | 0 | 0 |
| `deployments/metrics-platform/tests/test_lake.py` | 3 | 0 | 0 |
| `deployments/metrics-platform/tests/test_grading_lake.py` | 3 | 0 | 0 |

`make test`: `126 passed in 7.81s`. CI on `d53aadb`: `test` succeeded.

## Round 1's findings

| Finding | Now | How I know |
|---|---|---|
| Must-fix 1: invented metric behind a cited definition | Fixed in the prompt | Read: "even when the answer says which metric definition it used", with the MRR case. No test can show that the model follows it |
| Must-fix 2: excluded visitors and trials | Fixed | All four names are certified on the real list, and a lake test checks it |
| Must-fix 3: row count | Fixed | "one row more" fails without the check |
| Suggestion 1: punctuation | Fixed | `` `net_revenue` `` passes. "Net revenue (USD)" still fails in code; the prompt now asks for the name without the bracket |
| Suggestion 2: unfinished without an extraction | Fixed | Three cases fail without it |
| Suggestion 3: six untested changes | Fixed | All six are caught now |
| Design question: loose names | Settled | Strict matching stays, ADR-0021 is corrected, and Ajay has a note |

## What I ran

### The tests without the fixes

In a copy, one change at a time, then `test_grade.py`, `test_extract.py` and `test_grading_lake.py`:

```text
row count check removed                -> 1 failed
more rows than the reference allowed   -> 1 failed
old punctuation rule                   -> 1 failed
"-" kept in names                      -> 1 failed
extraction checked before the outcome  -> 3 failed
stop_reason ignored                    -> 4 failed
only max_tokens fails                  -> 2 failed
outcome ignored                        -> 2 failed
limit above the cap accepted           -> 1 failed
tool check removed                     -> 1 failed
first reason wins, not the closest     -> 1 failed
label ignored                          -> 1 failed
True equals 1                          -> 1 failed
an uncertified experiment name         -> 1 failed
MRR example turned round               -> all pass
```

The last one is expected: the tests use a fake client, so the prompt's effect isn't tested.

### `stop_reason` against the runner of #12

I merged this branch with PR 63 (`4d8cfa1`) in a temporary copy. There is no conflict, and all 139 tests of both pass. Then PR 63's own `run_question`, with a scripted API and the real MCP server, made the transcripts. Each run did the right query first:

```text
last reply                     outcome        with extraction        without
end_turn                       completed      pass                   error
max_tokens                     completed      fail wrong_behaviour   fail wrong_behaviour
model_context_window_exceeded  completed      fail wrong_behaviour   fail wrong_behaviour
stop_sequence                  completed      fail wrong_behaviour   fail wrong_behaviour
refusal                        model_refusal  fail wrong_behaviour   fail wrong_behaviour
tool_use up to the limit       max_turns      fail wrong_behaviour   fail wrong_behaviour
API error 400                  error          error                  error
```

This is what ADR-0021 and `evals/README.md` say. The runner always records the last reply's stop reason, so a finished answer can't fail for a missing one.

### Names against the real certified list

```text
certified:   experiment visitors, experiment excluded visitors, experiment conversions,
             experiment conversion rate, experiment trials, trial rate, `net_revenue`
uncertified: MRR, revenue, trials, experiment trial rate, Net revenue (USD), net revenue (NR)
```

So the implementer is right that my rule from round 1, "put experiment before each", would have failed "trial rate".

## Acceptance criteria

| Criterion | | Evidence |
|---|---|---|
| Every case in the issue is a test | ✅ | The cases listed in round 1, and now "as many rows": `tests/test_grade.py`, "one row more" and "one row fewer" |
| The prompt has no access to `reference`, `must_say` or `why`, and a test checks it | ✅ | `tests/test_grade.py::test_the_extraction_prompt_cannot_see_the_reference_why_or_must_say` |

## Findings

### Must-fix

None.

### Suggestions

1. **The experiment names belong to metrics-platform** (`packages/evals/extract.py`, the A/B test lines). `AGENTS.md` keeps anything specific to metrics-platform out of `packages/`. The four names are its metric labels, and "trial starts" is what its experiments count. **It bends the rule, but I wouldn't block on it:**
   - Nothing is wrong today. There is one deployment, and a lake test fails if a name stops being certified.
   - The harness already depends on that server's tool names and result fields (`spec.py`, `grade.py`).
   - With a second deployment it would give wrong grades: an experiment that counts purchases would have them listed as "experiment conversions", which may not be certified there.

   Better: ask metrics-platform for the missing synonyms ("excluded visitors", "trials"), as `AGENTS.md` asks, and then drop these lines. Or let the deployment supply the wording. An issue is enough for now.

## Not checked

- The real extraction call: no credentials. Whether the model follows the MRR and experiment lines shows only on the first real run.
- An experiment with visitors: the lake has none.
- `make platform`: not changed here.
