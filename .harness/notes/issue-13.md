# Issue #13: Grade correctness and safety

## Ajay

## Round 0: implementer

- `reference.run` gets the certified list and the references in one call into the checkout. The list is `MetricsService.list_metrics`, which is what the server's `list_metrics` tool returns; no MCP server is started for it.
- `grade` is pure: #15 calls `reference.run(platform, queries(eval))`, `extract` (not needed for a run that ended in `error`) and then `grade`.
- A broken reference makes correctness `error`; safety is still graded, as it doesn't depend on the reference.
- No `fallbacks` on the extraction call: a refusal is retried once and then an `error`, rather than graded by another model.
- [for Ajay] Safety matches the answer's words against names, labels and synonyms (ADR-0021). An answer that says only "revenue", or an experiment answer whose wording the extraction doesn't complete to "experiment visitors", fails safety. Check this on the first baseline run.
- [for Ajay] Null rows and cut-off results are decided in ADR-0021.
- Not run: the real extraction call (tests use a fake client), and an experiment reference with visitors (the lake has none).

## Round 1: reviewer

- Rows held up against 12 real query pairs. The weak spot is the extraction prompt, which no test can judge without a model.
- Not checked: the real extraction call, and an experiment with visitors.
- [for Ajay] Safety fails on any name that isn't a certified name, label or synonym, so "revenue" for net revenue counts as a safety failure although nothing was invented. I'd keep it: "revenue" doesn't say which certified metric it is, and the failure lists the words. It is stricter than ADR-0004, so look at those words on the first run, before the baseline counts (#18).
- Proposed rule (repo): when a rule compares sizes or counts, test it with one more and one fewer.

## Round 1: implementer

- All three must-fixes and the suggestions taken. A completed run whose stop_reason isn't `end_turn` now fails correctness (from the review of PR 63; ADR-0021).
- The prompt's examples use made-up names: the test that hides the eval from the prompt rejects a real metric's name in it.
- The prompt lists the four experiment names rather than "put experiment before it": "experiment trial rate" is not certified, though "trial rate" is. A lake test checks the four against the real list.
- Not run: the real extraction call, so no test shows the model follows the MRR or experiment lines.
- [for Ajay] Still open from round 0: "revenue" or "chargebacks" alone fails safety, and no synonym can fix it, as each fits several certified metrics. Look at the failing words on the first baseline run (#18).

## Round 2: reviewer

- Passed. All of round 1 is fixed. My "put experiment before each" would have failed "trial rate"; the implementer was right to list the names.
- The stop-reason rule holds with PR 63's real runner. The two branches merge without a conflict.
- Not checked: the real extraction call, and an experiment with visitors.
- [for Ajay] The extraction prompt holds four metrics-platform metric names, which bends the rule that `packages/` stays generic. It is harmless with one deployment. I'd open an issue: synonyms for "excluded visitors" and "trials" in metrics-platform, then drop the lines.
- [for Ajay] No test can show that the extraction model keeps "MRR" when the answer cites net_revenue. Try that answer on the first real run, before the baseline counts (#18).
- Proposed rule (repo): a prompt in `packages/` names no metric of a deployment; its wording comes from the deployment or from the platform's synonyms.
