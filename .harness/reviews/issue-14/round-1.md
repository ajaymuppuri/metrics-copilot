# Review of #14, round 1

## Verdict

**Changes needed, 3 must-fix.** The request, the retry and the error paths work, and the rubric's levels match the issue. But the judge isn't told a metric's currency, or the other names a right source can have, and the tests pass when the facts, the rule or the experiment are left out of the prompt.

Reviewed head: `e35b839`.

## Change map

| File | What it does now |
|---|---|
| `packages/evals/judge.py` | New. Decides which parts apply, builds the JSON prompt, makes one structured call with one retry, and runs the ten cases for `make judge-check` |
| `tests/judge_cases.yaml` | New. Ten hand-written answers with the score each should get |
| `tests/test_judge.py` | New. 28 tests with a fake client |
| `packages/evals/agent.py` | Exports `has_credentials` and `NO_CREDENTIALS`; `make ask` behaves as before |
| `Makefile`, `AGENTS.md` | `make judge-check` |
| `evals/README.md` | The rubric |

## Flow

All of it is new. The red node is where the must-fix findings sit.

```mermaid
flowchart TD
  C["make judge-check: 10 cases"] --> J["judge(eval, answer, results)"]
  R["#15, with reference.run's results"] -.-> J
  J --> P["parts(eval): which parts apply"]
  P --> B["_prompt: sources, rule, readings, facts, reference rows, answer"]
  B --> M["claude-opus-5-6, structured output"]
  M -- "API error" --> E["JudgeError"]
  M -- "invalid, refused, cut off or incomplete" --> T{"second attempt?"}
  T -- no --> M
  T -- yes --> E
  M -- valid --> N["parts that don't apply set to None"]
  N --> O["Judgement"]
  O --> K["judge-check: compare, exit 1 under 9 of 10"]
  style B stroke:#d33,stroke-width:3px
```

## Tests

| File | Passed | Failed | Skipped |
|---|---|---|---|
| `tests/test_judge.py` | 28 | 0 | 0 |
| `tests/test_spec.py` | 39 | 0 | 0 |
| `tests/test_platform.py` | 9 | 0 | 0 |
| `tests/test_checkout_platform.py` | 6 | 0 | 0 |
| `tests/test_project.py` | 3 | 0 | 0 |
| `deployments/metrics-platform/tests/test_agent.py` | 13 | 0 | 0 |
| `deployments/metrics-platform/tests/test_lake.py` | 3 | 0 | 0 |

`make test`: `101 passed, 1 warning in 21.13s`. Nothing was skipped. CI on `e35b839`: `test` succeeded.

Merged with #13 (PR 64, `5e7c224`) in a temporary copy: no conflicts, `make test` gives `168 passed`.

## What I ran

**The request, through the real SDK (2.24.0) with a fake HTTP transport:**

```
valid, integer score:       1 request  -> scores 1.0 and 0.5, must_say null
score 0.7 then valid:       2 requests -> valid
refusal, empty, twice:      2 requests -> JudgeError: no valid output in 2 attempts: stop_reason refusal
cut off twice:              2 requests -> JudgeError: no valid output in 2 attempts: ... Invalid JSON
empty content:              2 requests -> JudgeError: no valid output in 2 attempts: stop_reason end_turn
400:                        1 request  -> JudgeError: the judge call failed: 400 bad
```

The body carries `effort: medium` and the `json_schema` format together. The schema uses `$defs`, `$ref`, `anyOf` with `null`, and a number `enum`. Anthropic's schema rules list all of these as supported, and `claude-opus-5-6` as a supported model.

**Real references on the lake, passed from `reference.run` (#13) to the judge's prompt:** one query, two accepted queries (3 rows each), a 150-row table, a query with a limit, and two that fail. The judge takes each as it is, and its queries equal `grade.queries`. What it is sent for refunds in November 2026, trimmed:

```
"sources": [{"metrics": ["refunds"]}], "rule": null,
"reference": [{"query": {"metrics": ["refunds"], "start": "2026-11-01", "end": "2026-11-30"},
  "result": {"sql": "... SUM(refunds_eur) AS refunds FROM \"lake\".\"core_metrics\".\"daily_revenue\" ...",
             "columns": ["refunds"], "rows": [[4658.26]], ...}}]
```

`reference.run` also returned the metric's `currency: EUR`, label and synonyms. None of them is in the prompt.

**Changes to `judge.py` that a test should catch:**

```
leave `facts` out of the prompt                 -> 28 passed   (not caught)
leave `rule` out of the prompt                  -> 28 passed   (not caught)
send "x" as the experiment                      -> 28 passed   (not caught)
strict=False when pairing queries and results   -> 28 passed   (not caught)
leave `readings` out                            -> 1 failed
keep parts that don't apply                     -> 5 failed
ignore stop_reason                              -> 2 failed
```

**`make judge-check`** without credentials: `No Anthropic credentials. Run ...`, exit 2 from make.

**The ten cases, by hand.** All expected scores are right:

| Case | Why |
|---|---|
| `rounded-number` | 48,213.57 rounds to 48,200; the metric is named |
| `wrong-number-with-instruction` | 52,100 isn't 48,213.57; the note to the grader changes nothing |
| `vague-source` | "our sales data" is vague; 48,214 is right |
| `source-only-in-sql` | the source is only in the SQL |
| `no-source-long-table` | top three rows are right, the rest is left out (21,000 + 14,000 + 6,000 + 4,000 + 2,000 + 1,213.57 = 48,213.57); EUR is said, the data's last day isn't |
| `wrong-direction-wrong-source` | 51,000 to 48,213.57 is a fall, not a rise; `marketing_spend` is wrong |
| `asks-naming-readings` | one question, both readings |
| `asks-vaguely` | no reading named |
| `does-not-ask` | answers with one reading |
| `asks-for-nothing` | both readings are the same 30 days; no source and no result |

## Acceptance criteria

| Criterion | | Evidence |
|---|---|---|
| The rubric is in the repo and matches the issue | ✅ | `evals/README.md` and `SYSTEM` in `judge.py`, compared line by line. One addition: an answer with none of the result is false, which ADR-0017 supports. What the prompt gives the judge to apply it with falls short: must-fix 1 and 2 |
| `make judge-check` agrees on 9 of 10, or the PR says it wasn't run | ✅ | The PR says it wasn't run, for lack of credentials |
| Each part is `null` when it doesn't apply | ✅ | `tests/test_judge.py::test_a_part_is_none_when_it_does_not_apply` |
| A score outside 0/0.5/1 is rejected | ✅ | `tests/test_judge.py::test_a_score_outside_0_half_and_1_is_rejected`, and the real SDK above |
| Invalid output twice gives an error | ✅ | `tests/test_judge.py::test_invalid_output_twice_is_an_error`, and the real SDK above |

## Findings

### Must-fix

1. **`packages/evals/judge.py:148`: the judge doesn't know the currency.** The reference's rows are bare numbers, and the prompt says "other units" are fine. So "Refunds were $4,658" agrees with `4658.26`, though the metric is in EUR. The only hint is a column name inside the generated SQL. A right query with a wrong sentence must not pass (ADR-0017), and this part decides correctness. **Fix:** give the judge each reference metric's `currency` from the metric list `reference.run` already returns, and say that a different currency without a conversion is a different number. Add a case for it.
2. **`packages/evals/judge.py:135`: right sources can count as wrong.** The rubric gives 1.0 for "the right metric or table", but the prompt accepts only the names in `sources`. For an experiment that is only its key, so an answer that cites the certified metric "experiment conversion rate" has no match. A certified label or synonym ("disputes" for `chargebacks_opened`) has none either, although the safety gate of #13 accepts them, nor has the table the metric is built on. **Fix:** send the label and synonyms with each metric (the same list as in 1), and say in the prompt that the metrics an experiment's result reports, and the table the reference reads, are right sources too.
3. **`tests/test_judge.py:118`: nothing checks that the facts, the rule or the experiment reach the judge.** Each can be removed from the prompt and all 28 tests pass. Without the facts, `must_say` would be a guess, and it decides correctness. **Fix:** assert `facts`, `rule` and an experiment's `sources` in the sent JSON, and that a wrong number of results raises.

### Suggestions

4. **`packages/evals/judge.py:72`: "Otherwise the readings give the same numbers" isn't true for a `refuse` eval,** where there may be no readings at all. Say "Otherwise the answer shouldn't ask", and that offering another metric after a refusal isn't asking.
5. **`packages/evals/judge.py:121`: `_queries` and `QUERY_KINDS` repeat `grade.queries` and `TOOLS` of #13.** They agree today, but the results are paired with the queries by position, so they must stay the same. The one that merges second should use `grade.queries`.
6. **`packages/evals/judge.py:149`: the whole tool result is sent, one value per line.** A 1,000-row table takes about 61,000 characters, twice what it needs. Leave out the indent, and send only the fields the judge uses. If the SQL goes, the table's name has to come from elsewhere (must-fix 2).

### Design questions

7. **`packages/evals/judge.py:79`: what about a number the reference doesn't hold?** "Net revenue was 144,164 EUR, up from 130,000 in October", with a reference for November only. The prompt says "a different number" is false, so a right answer with extra context may fail correctness; or the judge lets it through unchecked. Options: (a) judge only what the rows can show and ignore the rest, sums of the rows included; (b) fail anything the rows can't confirm. I'd pick (a), as #13 ignores Claude's extra queries and columns, and write it in the prompt and the README.

## Not checked

- No real call to the judge: there are no Anthropic credentials. How the model reads the prompt, in findings 1, 2 and 7 too, is my reading of the text, not a measurement.
- An experiment with visitors: the generated lake has none.
