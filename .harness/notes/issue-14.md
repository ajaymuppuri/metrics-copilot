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
