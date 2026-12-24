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
