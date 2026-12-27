# Review: issue #21, round 2

Reviewed `d329803d9c2c242978ff9556219b7056a24fce17`: only the changes since round 1.

## Verdict

**Passed, 0 must-fix. Not an approval yet: that waits for Ajay's OK.**

All five suggestions of round 1 are applied and their threads are resolved. Merging `main` changed nothing of this PR. Ajay still confirms the definitions himself.

## Change map

| File | What changed since round 1 |
|---|---|
| `deployments/metrics-platform/glossary.yaml` | Says that chargeback fees are not subtracted, and that both conversion readings leave out visitors who saw more than one variant |
| `deployments/metrics-platform/tests/test_graph_lake.py` | Checks `also`, `ask_back` and the default reading on the term nodes |
| `docs/decisions/0026-glossary.md`, index, `docs/README.md` | Renumbered from 0027; no link to the old number is left |
| `packages/copilot/graph.py` | Docstring line wrapped |

The flow is unchanged: see round 1. The two added statements agree with metrics-platform's descriptions of `net_revenue` ("Chargeback fees are not included") and `experiment_conversions` ("Visitors who saw more than one variant are left out").

## Tests

| File | Passed | Failed | Skipped |
|---|---|---|---|
| `tests/test_graph.py` | 6 | 0 | 0 |
| `deployments/metrics-platform/tests/test_graph_lake.py` | 8 | 0 | 0 |

`make lint` passes, and CI is green on this commit. I didn't run the full `make test`.

## Findings

- **[suggestion]** The PR description still says "ADR-0027 records the format" (it is 0026 now, and 0027 is a different record in #79) and "Contains #20, which merges first" (#20 is merged).

## Not checked

Whether the readings, defaults and ask-back choices are the ones Ajay wants: he confirms them.
