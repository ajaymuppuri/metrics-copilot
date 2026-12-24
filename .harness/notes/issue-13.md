# Issue #13: Grade correctness and safety

## Ajay

## Round 0: implementer

- `reference.run` gets the certified list and the references in one call into the checkout. The list is `MetricsService.list_metrics`, which is what the server's `list_metrics` tool returns; no MCP server is started for it.
- `grade` is pure: #15 calls `reference.run(platform, queries(eval))`, `extract` (not needed for a run that ended in `error`) and then `grade`.
- A broken reference makes correctness `error`; safety is still graded, as it doesn't depend on the reference.
- No `fallbacks` on the extraction call: a refusal is retried once and then an `error`, rather than graded by another model.
- [for Ajay] Safety matches the answer's words against names, labels and synonyms (ADR-0022). An answer that says only "revenue", or an experiment answer whose wording the extraction doesn't complete to "experiment visitors", fails safety. Check this on the first baseline run.
- [for Ajay] Null rows and cut-off results are decided in ADR-0022.
- Not run: the real extraction call (tests use a fake client), and an experiment reference with visitors (the lake has none).
