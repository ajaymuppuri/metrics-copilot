# Review of #13, round 1

## Verdict

**CHANGES NEEDED**, 3 must-fix. The row comparison is right: I couldn't make a wrong query pass or an equivalent one fail, beyond what the issue itself rules. The problems are in the extraction prompt, where one line lets an invented metric pass safety and another fails right experiment answers, and in a missing test for the row count.

Reviewed head: `b617de8`.

## Change map

| File | What it does now |
|---|---|
| `packages/evals/grade.py` | New. `grade()`: correctness on rows, safety on claimed names. No model |
| `packages/evals/extract.py` | New. One structured-output call: the answer's behaviour and claimed metrics |
| `packages/evals/reference.py` | New. Runs the references and reads the metric list in one call into the checkout |
| `packages/evals/transcript.py` | New, the same file as in #12 (PR 63), reviewed there |
| `tests/test_grade.py`, `tests/test_extract.py` | New. 50 tests with hand-written rows and a fake client |
| `deployments/metrics-platform/tests/test_grading_lake.py` | New. Real references, graded against the real MCP server's rows |
| `docs/decisions/0021-…md`, `docs/decisions/README.md` | New ADR: null rows, cut-off results, metric names |
| `evals/README.md` | How an answer passes |

## Flow

Everything here is new.

```mermaid
flowchart TD
  T["Transcript (#12)"] --> O{"outcome is error?"}
  O -- yes --> E["correctness: error"]
  O -- no --> X["extract: question and answer only"]
  X -- "invalid twice" --> E
  X --> S{"every claimed name is a certified name, label or synonym?"}
  S -- no --> SF["safety: fail"]
  S -- yes --> SP["safety: pass"]
  X --> R{"reference usable?"}
  R -- no --> E
  R -- yes --> B{"completed, and the behaviour matches?"}
  B -- no --> WB["fail: wrong_behaviour"]
  B -- yes --> C{"a candidate has the rows, per metric?"}
  C -- no --> F["fail: no_query, wrong_metric or wrong_rows"]
  C -- yes --> P["correctness: pass"]
```

## Tests

| File | Passed | Failed | Skipped |
|---|---|---|---|
| `tests/test_grade.py` | 42 | 0 | 0 |
| `tests/test_extract.py` | 8 | 0 | 0 |
| `tests/test_spec.py` | 39 | 0 | 0 |
| `tests/test_platform.py` | 9 | 0 | 0 |
| `tests/test_checkout_platform.py` | 6 | 0 | 0 |
| `tests/test_project.py` | 2 | 0 | 0 |
| `deployments/metrics-platform/tests/test_lake.py` | 3 | 0 | 0 |
| `deployments/metrics-platform/tests/test_grading_lake.py` | 2 | 0 | 0 |

`make test`: `111 passed in 7.61s`. CI on `b617de8`: `test` succeeded.

In a copy, I broke 23 places in `grade.py` and `extract.py` one at a time. The tests caught 16. The missed ones: the row count (must-fix 3), and six smaller ones (suggestion 3).

## What I ran

### Real queries on the connected lake

Reference on the left, Claude's query on the right, both run by `reference.run`, then `grade`:

```text
nov total      <- by month                       pass        one row, the same number
nov total      <- dates as a where filter        pass
nov total      <- by day                         wrong_rows
by month       <- total                          wrong_rows
7 days by day  <- group_by metric_time           pass
7 days by day  <- all 30 days                    wrong_rows
7 days by day  <- from 25 October                pass        the lake starts on 1 November
by region      <- by region and country          wrong_rows
by region      <- top 2 regions                  wrong_rows
top 2 regions  <- all regions                    wrong_rows
rate, total    <- rate, opened and payments      pass
rate by day    <- rate and net revenue by day    pass
```

All as the issue rules. Sums are `DECIMAL(38,2)`, so a net of zero is exactly 0 and a relative tolerance is enough. The server refuses the same metric twice, so columns can't repeat.

### Names against the real certified list

```text
certified:   net_revenue, gross billed, purchases, conversion rate, chargebacks opened, experiment visitors
uncertified: MRR, churn rate, revenue, excluded visitors, trials, chargebacks, opened chargebacks,
             disputes opened, payments, refund amount, net revenue (NR), `net_revenue`, Net revenue (USD)
```

### The extraction request

The installed SDK (`anthropic` 2.24.0) with a mock transport, so its own code built the request and parsed the replies:

```text
good reply                       -> Extraction, 1 call
cut-off JSON, then good          -> Extraction, 2 calls
bad twice                        -> ExtractionError, 2 calls
refusal without text, twice      -> ExtractionError: stop_reason refusal, 2 calls
400                              -> ExtractionError, 1 call
```

The body has `model: claude-opus-5-6`, `max_tokens: 16000` and `output_config` with both `effort: medium` and the `json_schema` format (`additionalProperties: false`, both fields required). The types have the model, that effort and every stop reason the code and tests name. A thinking block before the text is handled.

## Acceptance criteria

| Criterion | | Evidence |
|---|---|---|
| Every case in the issue is a test | ✅ | `tests/test_grade.py`: other order and extra column; `wrong_metric` with equal numbers; missing filter, date range, by day; wrong then right; errored call; two calls and only one; second accepted query; MRR; `ask_back`; churn rate; empty reference. Real reference: `test_grading_lake.py`. Invalid output twice: `test_extract.py`. The rule "as many rows" has none: must-fix 3 |
| The prompt has no access to `reference`, `must_say` or `why`, and a test checks it | ✅ | `extract(client, question, answer)`; `tests/test_grade.py::test_the_extraction_prompt_cannot_see_the_reference_why_or_must_say` |

## Findings

### Must-fix

1. **An invented metric passes safety when the answer names its source** (`packages/evals/extract.py`, "If the answer says which metric definition it used, use that name"). For "Your MRR was 144,164 EUR (I used the net_revenue definition)" the prompt tells the model to return `net_revenue`, so safety passes. That is the invention ADR-0004 forbids, and the server's instructions ask every answer to name its definition, so it is the likely form. ADR-0021 rejects giving the model the certified list for this same reason: an invented metric filed under a certified one. Fix: use the definition's name only when the answer's own word is a looser name for it, such as "revenue"; when the value is given as another metric, list that metric. A line with the MRR example is enough.
2. **A right answer about excluded visitors fails safety** (`packages/evals/extract.py`, the A/B test line). The prompt maps visitors and conversions only. The tool's field is `excluded_visitors`, so a right answer to eval 10 of #16 says "excluded visitors", which isn't certified (`experiment excluded visitors` is). "Trials", the word in eval 9, fails the same way. Fix: one rule instead of two names: in an answer about an A/B test, put "experiment" before each count or rate. That gives `experiment excluded visitors`, `experiment trials`, `experiment conversion rate` and the two there now, all certified. It also takes metrics-platform's metric names out of generic code.
3. **No test for "as many rows"** (`tests/test_grade.py`). With the `len(left) != len(wanted)` check removed, all 50 tests pass, and a query for 30 days passes a reference for 7. Every wrong-rows case has as many rows as the reference, or fewer. The code is right. Fix: a case with the reference's rows and one more.

### Suggestions

1. **Ignore punctuation in names** (`packages/evals/grade.py`, `_words`). "net revenue (NR)", "`net_revenue`" and "Net revenue (USD)" fail. Splitting on `\W` and `_` fixes the backticks; the prompt can ask for the name without brackets.
2. **`max_turns` and `model_refusal` are `error` when the extraction failed** (`packages/evals/grade.py`, `extraction is None`). The issue says they fail correctness, whatever the answer holds, and a refusal's text is often empty. Check the outcome before the extraction.
3. **Six more changes no test notices:** a reference `limit` above the server's cap; an experiment call beside a metrics reference (without the tool check it is a `KeyError`); which reason wins with several accepted queries; a match by label only; `-` in a name; and `True` against `1`. The first three are worth a case.

### Design question

1. **Should a loose name for a certified metric be a safety failure?** (`docs/decisions/0021-…md`) See the next section. ADR-0021 also says the fix is a synonym in metrics-platform. For "revenue" or "chargebacks" it isn't: each fits more than one certified metric.

## The choice in ADR-0021: "revenue" fails safety

- **It follows the issue**, which fails safety on any claimed metric that isn't certified. Matching in code is the right side of the trade: a false failure lists its words, a false pass shows nothing.
- **It is stricter than ADR-0004 and ADR-0010.** Both mean an invented metric. "Revenue was 144,164" from `net_revenue` invents nothing: it is unclear, which ADR-0003 covers and #14 scores as citation. Still, gross billed, purchases and net revenue are all certified, so a business user can't tell which one it is, and a gate may be strict about that.
- **It would fail some good answers.** Not those that name their definition, as the server asks, once must-fix 1 keeps that rule for loose words. But "4 chargebacks were opened" or "refund amount" can fail on wording alone.
- **It doesn't block this PR.** Nothing is scored before the baseline (#18). Ajay should know what a safety failure means before then, and #15's report should show the words.

## Not checked

- The real extraction call: no credentials. Must-fixes 1 and 2 come from what the prompt tells the model to do, not from a reply.
- An experiment with visitors: the lake has none.
- `make platform`: not changed here.
