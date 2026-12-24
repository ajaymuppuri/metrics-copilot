# Issue #14: Judge citation, ask-back and required facts

## Ajay

## Round 0: implementer

- `judge(client, eval, answer, results)` in `packages/evals/judge.py`; `results` is what `reference.run` returns for the eval's queries. Which parts apply is decided in code from the eval, and the model's value for any other part is dropped.
- The prompt's data is one JSON object, so quotes or tags in an answer can't pass for another field.
- `agent.py` now exports `NO_CREDENTIALS` and `has_credentials`, so `make ask` and `make judge-check` stop the same way.
- Assumption: an `answer` with no number at all doesn't `reports_result` (ADR-0017: the answer must report the result). The issue only names a different number, direction or group.
- Assumption: `citation` is scored for a `rule` answer too ("for `answer`"), against the rule and question, since it has no metric to match.
- Assumption: a case agrees when every score and truth value is equal; reasons aren't compared. `make judge-check` exits 1 under 9 of 10.
- Assumption: `max_tokens` 16,000 and effort `medium`, as in the runner and the extraction; neither is measured.
- [for Ajay] `make judge-check` was not run against the real API: there are no Anthropic credentials here. The rubric's wording is untested on the model.
- [for Ajay] No server-side refusal `fallbacks`, as in the runner and extraction: a refused judge call is retried once, then the eval is an `error`.

## Round 1: reviewer

- The request is sound: checked with the real SDK over a fake transport, and the schema against Anthropic's schema rules. The branch merges with #13 without conflicts, 168 tests pass together, and the judge takes `reference.run`'s results as they are.
- For #15: skip the judge when the run didn't complete or the reference can't be used. An empty answer scores 1.0 for `ask_back` (it doesn't ask), which would lift the mean, and a failed reference gives it `{"error": ...}` to compare with.
- [for Ajay] Design question 7: may an answer add a number the reference doesn't hold, such as last month's? The reviewer would ignore it, as #13 does with extra queries.
- [for Ajay] The judge has never been run for real. Run `make judge-check` once there are credentials, before the baseline (#18).
- Proposed rule (repo): a test of a model call asserts every field the prompt is meant to carry, since a fake client accepts any prompt.

## Round 1: implementer

- The judge now takes `sources`, from `describe_sources(platform, eval)`: per reference query, each metric's name, label, synonyms, currency and type and its table, and for an experiment its key. #15 passes it to `judge` next to the results.
- An experiment's metrics are those on the semantic models of the platform's `EXPERIMENT_METRICS`; a metric's table is the one in its lineage that no other table there is built from. Both come from `describe_metric`.
- Tried every table in the lineage: it also gave `revenue_events`, which `daily_revenue` is built from and the metric doesn't read.
- The result's SQL is no longer sent to the judge: the tables are in `sources`.
- Assumption: an amount in another currency fails unless the answer also states it in the metric's currency. A conversion alone can't be checked against the rows.
- Design question 7, settled: an extra number the rows don't hold doesn't fail `reports_result` unless it is presented as the answer.
- `_queries` and `QUERY_KINDS` still repeat #13's `grade.queries` and `TOOLS`, as PR 64 isn't merged. Whichever merges second reuses them.
- [for Ajay] `tests/judge_cases.yaml` now has 11 cases, not the issue's 10: one added for a wrong currency. `make judge-check` still needs 9 in 10, so 10 of 11.
- [for Ajay] `make judge-check` still hasn't run for real (no credentials), so the new wording on currency, sources and extra numbers is untested on the model.

## Round 2: reviewer

- All 15 certified metrics get the right table, names, synonyms and currency from `describe_sources`. The shorter `lineage[0]` gives the same today but would miss a second table, so I didn't ask for it.
- For #15: call `describe_sources` only once the reference results are usable. An unknown metric is an `{"error": ...}` from `reference.run` but a `PlatformError` from `describe_sources`, which would stop the whole run.
- Whichever of PR 64 and 65 merges second replaces `_queries` and `QUERY_KINDS` with `grade.queries`. The two merge without a conflict, so git won't remind anyone.
- [for Ajay] The judge has still never been run for real. Run `make judge-check` once there are credentials, before the baseline (#18): taking the currency rule out of the prompt fails no test, so only that run can check it.

## After round 2: implementer
- #13 is merged, so the judge now uses `grade.queries`, as agreed in round 2. Same queries as before: only an `answer` eval can hold one.
