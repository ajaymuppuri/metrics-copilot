# Review of #14, round 2

## Verdict

**Passed, 0 must-fix. Not an approval yet: that waits for Ajay's OK.** The three must-fix findings of round 1 are fixed, and tests on the sent JSON and the sources fail when a fix is taken out. `describe_sources` gives the right table, names and currency for all 15 certified metrics. The prompt's wording has still never been tried on the real model.

Reviewed head: `0c63ee5`.

## Change map

Since round 1 (`e35b839`):

| File | What changed |
|---|---|
| `packages/evals/judge.py` | New `describe_sources` reads every right source from the platform. `judge` takes `sources`. The prompt covers currency, sources, extra numbers and refusals. The JSON is compact and has no SQL |
| `deployments/metrics-platform/tests/test_judge_sources.py` | New. 3 tests of the sources on the lake |
| `tests/test_judge.py` | Compares the whole sent JSON for each kind of eval; a wrong number of results or sources raises |
| `tests/judge_cases.yaml` | `sources` for each metric case, and an 11th case, `wrong-currency` |
| `evals/README.md`, `AGENTS.md` | The rubric's wording, and "9 in 10" |

## Flow

Green is new in this round.

```mermaid
flowchart TD
  E["eval with a reference query"] --> D["describe_sources"]
  D --> K{"metrics or experiment?"}
  K -- metrics --> N["the query's metrics"]
  K -- experiment --> X["certified metrics on the experiment's semantic models"]
  N --> S["name, label, synonyms, currency, type, own table"]
  X --> S
  D -- "unknown metric" --> PE["PlatformError"]
  S --> P["_prompt: compact JSON, no SQL"]
  R["reference.run's results (#13)"] --> P
  P -- "count differs" --> V["ValueError, no call made"]
  P --> M["claude-opus-5-6, one retry"]
  M --> O["Judgement or JudgeError"]
  classDef new stroke:#2a2,stroke-width:3px
  class D,K,N,X,S,PE,V new
```

## Tests

| File | Passed | Failed | Skipped |
|---|---|---|---|
| `tests/test_judge.py` | 35 | 0 | 0 |
| `deployments/metrics-platform/tests/test_judge_sources.py` | 3 | 0 | 0 |
| `tests/test_spec.py` | 39 | 0 | 0 |
| `tests/test_platform.py` | 9 | 0 | 0 |
| `tests/test_checkout_platform.py` | 6 | 0 | 0 |
| `tests/test_project.py` | 3 | 0 | 0 |
| `deployments/metrics-platform/tests/test_agent.py` | 13 | 0 | 0 |
| `deployments/metrics-platform/tests/test_lake.py` | 3 | 0 | 0 |

`make test`: `111 passed, 1 warning in 29.63s`. Nothing was skipped. CI on `0c63ee5`: `test` succeeded.

Merged with #13 (PR 64, `5e7c224`) in a temporary copy: no conflicts, `make test` gives `178 passed`.

## What I ran

**`describe_sources` for each of the 15 certified metrics,** compared with the platform's own `describe_metric` (semantic model, lineage, currency):

| Metrics | Table | Currency | Right |
|---|---|---|---|
| `chargeback_fees`, `credits`, `discounts`, `gross_billed_revenue`, `lost_chargebacks`, `net_revenue`, `purchases_revenue`, `refunds` | `core_metrics.daily_revenue` | EUR | ✅ 8 |
| `card_payments`, `chargeback_rate`, `chargebacks_opened` | `core_metrics.daily_revenue` | null | ✅ 3 |
| `experiment_conversion_rate`, `experiment_conversions`, `experiment_excluded_visitors`, `experiment_visitors` | `core_metrics.experiment_visitors` | null | ✅ 4 |

Name, label, synonyms and currency also equal those `reference.run` (#13) returned for the metrics I queried. An experiment gives its key, the four experiment metrics and their table. A query over both kinds of metric gives both tables. One call takes about 0.9 s.

**Is it in proportion?** Yes.

- The table can't come from the result's SQL: an experiment's result has none.
- The conversion rate has to be found through the semantic model: the platform's `EXPERIMENT_METRICS` lists only the three counts.
- `d["lineage"][0]["table"]` would be two lines shorter and gives the same for all 15 today. It would miss the second table of a metric built on two semantic models, so the longer form earns its place.
- With #13 merged, `reference.run`'s metric list also has the names and currency, but not the tables, so this call is still needed.

**Real references through `reference.run`, `describe_sources` and the prompt,** in the merged copy. For refunds in November 2026:

```
"sources":[{"metrics":[{"name":"refunds","label":"Refunds","synonyms":["refund"],"currency":"EUR","type":"simple"}],
            "tables":["core_metrics.daily_revenue"]}],
"reference":[{"query":{"metrics":["refunds"],"start":"2026-11-01","end":"2026-11-30"},
              "result":{"columns":["refunds"],"rows":[[4658.26]],...}}]
```

Two accepted queries and an experiment work too. An unknown metric gives `{"error": "unknown_metric: ..."}` from `reference.run`, but a `PlatformError` (`KeyError: 'nope'`) from `describe_sources`.

**Taking each fix out, on the two judge test files:**

```
leave facts out                              -> 3 failed
leave rule out                               -> 2 failed
leave sources out                            -> 2 failed
leave readings out                           -> 1 failed
no check on the number of sources            -> 2 failed
strict=False for the results                 -> 2 failed
sources in reverse order                     -> 1 failed
send the SQL                                 -> 1 failed
send indented JSON                           -> 1 failed
no currency                                  -> 2 failed
no synonyms                                  -> 1 failed
every table of the lineage                   -> 2 failed
an experiment without its conversion rate    -> 1 failed
an experiment without its key                -> 1 failed
describe the queries in reverse order        -> 1 failed
lineage[0] instead of the subtraction        -> 38 passed (same result today)
no currency rule in the system prompt        -> 38 passed (only `make judge-check` can catch it)
```

**`make judge-check`** without credentials: `No Anthropic credentials. Run ...`, exit 2 from make.

## Acceptance criteria

| Criterion | | Evidence |
|---|---|---|
| The rubric is in the repo and matches the issue | ✅ | Read `SYSTEM` and `evals/README.md` against the issue. The currency rule and the settled rule on extra numbers are clarifications |
| `make judge-check` agrees on 9 of 10, or the PR says it wasn't run | ✅ | No credentials; the PR says "was **not run**". With 11 cases it takes 10 |
| Each part is `null` when it doesn't apply | ✅ | `tests/test_judge.py::test_a_part_is_none_when_it_does_not_apply` |
| A score outside 0/0.5/1 is rejected | ✅ | The parametrised score test in `tests/test_judge.py`, for 0.25, 0.7, 2 and -1 |
| Invalid output twice gives an error | ✅ | `tests/test_judge.py::test_invalid_output_twice_is_an_error` |

## Findings

No new findings. Round 1:

| # | Finding | Now |
|---|---|---|
| 1 | must-fix: currency | Fixed |
| 2 | must-fix: right sources counted as wrong | Fixed |
| 3 | must-fix: prompt fields untested | Fixed |
| 4 | suggestion: wording for `refuse` | Fixed |
| 5 | suggestion: `_queries` repeats #13's `grade.queries` | Agreed, not done yet: for whichever of PR 64 and 65 merges second. Thread left open as the reminder |
| 6 | suggestion: size of the prompt | Fixed |
| 7 | design question: extra numbers | Settled: ignored unless presented as the answer |

## Not checked

- No real call to the judge: there are no Anthropic credentials. Whether the model follows the new wording on currency, sources and extra numbers is unmeasured.
- An experiment with visitors: the generated lake has none.
