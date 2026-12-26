# Review: citation gate (PR 70), round 2

Reviewed head: `32a1977c926c55e67f8f97e3861850b78bcbf580` (only what changed since `cb91db0`)

## Verdict

**Passed, 0 must-fix. Not an approval yet: that waits for Ajay's OK.** Both suggestions of round 1 are applied. One new suggestion, not blocking.

## Round 1's points

| # | Point | Now |
|---|---|---|
| 1 | Is repeating the question's word a 0 or a 0.5? | ✅ 0, in the judge's prompt, the rubric and a new judge case where the source is the only fault |
| 2 | `evals/README.md` left the citation out in two places | ✅ Both name it, and `must_say`, `reports_result` and `no_source` are listed as reasons |

## Change map

| File | What it does now |
|---|---|
| `packages/evals/judge.py` | The prompt says "Net sales were 5 EUR" names no source |
| `tests/judge_cases.yaml` | New case `only-repeats-the-question`: right number, citation 0 |
| `tests/test_judge.py` | Counts for 12 cases; 9 in 10 now takes 11, and 10 fails |
| `evals/README.md` | The rubric and the failure reasons |

The flow is the one in [round 1](round-1.md#flow): only the judge's instructions changed.

## Tests

`pytest tests/test_judge.py tests/test_run.py` on this head: 93 passed. The full `make test` was run by the coordinator, not by me: 308 passed, references 19 passed and 1 rule.

## Findings

No must-fix, no design questions.

1. **[suggestion]** `packages/evals/judge.py:101`: the new sentence covers a figure given "under the name the question used". It doesn't cover one given under the metric's own name when the question used other words. The golden eval `gross-billed-by-plan-november` asks "How much did we bill on each plan tier…"; "Gross billed revenue was X EUR on Pro" cites nothing, but the prompt rules out 1.0 for it and doesn't say 0 or 0.5. Dropping the condition settles it: "An answer that only gives the figure under a metric's name, such as "Net sales were 5 EUR", without presenting it as the source, names no source." The rubric in `evals/README.md:162` would change with it.

## Not checked

The real judge (`make judge-check`): there are no Anthropic credentials here, so how it scores the new case is unknown.
