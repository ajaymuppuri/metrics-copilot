# Review: citation gate (PR 70), round 1

Reviewed head: `ddb315954a23f59969e454e34eda61d479cbcd8e`

## Verdict

**Passed, 0 must-fix. Not an approval yet: that waits for Ajay's OK.** An answer with no source or a wrong one now fails correctness with the reason `no_source`, and a vague source still passes, as Ajay asked. Two suggestions, neither blocking; the first is worth doing before the baseline.

## Change map

| File | What it does now |
|---|---|
| `packages/evals/run.py` | A citation of 0 turns a passing correctness into a fail, reason `no_source`, with the judge's reason as the detail |
| `packages/evals/judge.py` | Docstring only; the judge's prompt is unchanged |
| `tests/test_run.py` | Citation 0 fails; 0.5 and none still pass |
| `docs/decisions/0022-no-source-fails.md`, `0010-grading.md`, `README.md` | The decision, its alternatives, and the links to it |
| `evals/README.md`, `AGENTS.md` | The rule, where grading is described |

## Flow

```mermaid
flowchart TD
    A[Answer finished] --> G{Gate on the query}
    G -->|error| E[error, not judged]
    G -->|fail| F1[fail, the gate's reason stays]
    G -->|pass| J[Judge]
    J -->|gives no valid output twice| E2[error]
    J --> M{must_say false?}
    M -->|yes| F2[fail: must_say]
    M -->|no| R{reports_result false?}
    R -->|yes| F3[fail: reports_result]
    R -->|no| C{"citation = 0? (new)"}
    C -->|yes| F4["fail: no_source (new)"]
    C -->|0.5, 1 or not scored| P[pass]
```

## Tests

`make test` passed: `308 passed, 1 warning`, then `19 passed, 0 failed, 1 rule` from the reference check. No test was skipped.

| File | Passed | Failed | Skipped |
|---|---|---|---|
| `tests/test_run.py` (changed) | 57 | 0 | 0 |
| `tests/test_judge.py` | 36 | 0 | 0 |
| `tests/test_report.py` | 33 | 0 | 0 |
| `tests/test_grade.py` | 59 | 0 | 0 |
| `tests/test_spec.py` | 41 | 0 | 0 |
| 6 other files in `tests/` | 46 | 0 | 0 |
| 7 files in `deployments/metrics-platform/tests/` | 36 | 0 | 0 |

## Criteria (from Ajay's request)

| Criterion | | Evidence |
|---|---|---|
| No source, or a wrong one, fails completely | ✅ | `tests/test_run.py::test_a_false_judge_check_fails_correctness[judgement2-no_source]`; the judge gives both a 0 |
| A vague source passes, with the lower score | ✅ | `tests/test_run.py::test_a_vague_source_or_none_expected_still_passes[Score.PARTLY]` |
| Refusals and questions back aren't affected | ✅ | The same test with `None`; `judge.parts` asks for a citation only when the behaviour is `answer` |
| The report and the comparison show it | ✅ | "Report and comparison" in the full report |
| Docs and an ADR moved with it | ✅ | ADR-0022, its index, ADR-0010's status, `AGENTS.md`, `evals/README.md`. `docs/plan.md` points to ADR-0010 and needs no change |

## What I ran

**`_judged` over every combination** of citation, `reports_result` and the query gate (trimmed):

```text
citation  reports  gate   ->  correctness  reason
0         true     pass       fail         no_source
0         false    pass       fail         reports_result
0         true     fail       (unchanged)  (the gate's own reason stays)
0.5       true     pass       (unchanged: pass)
1         true     pass       (unchanged: pass)
none      true     pass       (unchanged: pass)
```

**Breaking the new lines on purpose**, then `pytest tests/test_run.py`. Each break fails one test:

```text
fail on 0.5 too          FAILED test_a_vague_source_or_none_expected_still_passes[Score.PARTLY]
never fail on citation   FAILED test_a_false_judge_check_fails_correctness[judgement2-no_source]
no check for None        FAILED test_a_vague_source_or_none_expected_still_passes[None]
```

### Report and comparison

Two made-up runs, where eval `x` goes from a cited answer to one with no source:

```text
| correctness pass rate | 2/2 (100%) | 1/2 (50%) |
| citation, mean | 0.75 | 0.25 |
Now failing in B: x
**B is worse: correctness drops.**
| x | metric | 0/1 | ... | citation 0.00 | ... | why not passing: no_source |
```

## Findings

No must-fix, no design questions.

1. **[suggestion]** `evals/README.md:162` (and `SYSTEM` in `packages/evals/judge.py`, `tests/judge_cases.yaml`): the line between 0 and 0.5 now decides the pass rate, and the likeliest answer sits on it. "Net sales in November 2026 were 48,214 EUR." only repeats the question's word. The prompt rules out 1.0 for it, but doesn't say whether it is 0 ("no source") or 0.5 ("vaguely"). `judge_cases.yaml` has no such case, and no case where the source is the only fault. Say in the prompt which score it gets (0 fits "only give answers that have a cited source") and add it as a case, before #18. ADR-0022 discusses only the line between vague and clear, not this one.
2. **[suggestion]** `evals/README.md:178`: "Either one false fails correctness" leaves out a `citation` of 0, and the list of failure reasons under "Correctness" names only the query gate's. Name `must_say`, `reports_result` and `no_source` there, so a reader of a report can look each one up.

## Not checked

The real judge (`make judge-check`) and a real eval run: there are no Anthropic credentials here. So how the judge scores the answer in suggestion 1 is unknown.
