# Review of #11, round 2

## Verdict

**Passed, 0 must-fix. Not an approval yet: that waits for Ajay's OK.** A key written twice is now rejected at every depth, with its name and line. Both suggestions were taken, and nothing that loaded correctly in round 1 broke.

Reviewed head: `a9a0dc0`.

## Change map

What changed since round 1:

| File | What it does now |
|---|---|
| `packages/evals/spec.py` | `_Loader`, a `SafeLoader` that raises an error on a repeated key; `_load` reads every eval with it |
| `tests/test_spec.py` | 3 more tests: a repeated `reference`, a repeated `where` inside one, `differ` with one metric |
| `evals/README.md` | A `where` example, and the rule on repeated keys |
| `docs/decisions/0018-eval-format.md` | A key written twice is listed as an error |

The rest of the PR is as in [round 1](round-1.md).

## Flow

```mermaid
flowchart TD
  A["make evals-check"] --> B["load_evals: each file in both folders"]
  B --> C["_Loader reads the YAML (new)"]
  C --> D{"A key written twice, at any depth? (new)"}
  D -- yes --> P["Problem: file, key and line"]
  D -- no --> E{"Eval model and folder rules"}
  E -- broken --> P
  E -- fine --> G["Eval, then counts"]
  P --> X["EvalError naming every bad file, exit 1"]
```

## Tests

| File | Passed | Failed | Skipped |
|---|---|---|---|
| `tests/test_spec.py` | 39 | 0 | 0 |
| `tests/test_platform.py` | 9 | 0 | 0 |
| `tests/test_checkout_platform.py` | 6 | 0 | 0 |
| `tests/test_project.py` | 2 | 0 | 0 |
| `deployments/metrics-platform/tests/test_lake.py` | 3 | 0 | 0 |

`make test`: `59 passed in 3.21s`. CI on `a9a0dc0`: `test` succeeded, 59 passed, none skipped.

In a copy, going back to `SafeLoader` fails the two repeated-key tests, and lowering `differ`'s minimum to 1 fails the new `differ` row.

## What I ran

### Repeated keys

Files in a temporary folder, through `load_evals()`:

```text
REJECT two kinds            key 'reference' is written twice (line 8)
REJECT status twice         key 'status' is written twice (line 7)
REJECT where twice          key 'where' is written twice (line 10)
REJECT in a list of queries key 'start' is written twice (line 9)
REJECT quoted 'status'      key 'status' is written twice (line 7)
ACCEPT YAML merge (<<) with an override, and a chain of merges: right values
```

### The command

```text
$ make evals-check DEPLOYMENT_DIR=<temporary folder>
.../golden/one.yaml: key 'reference' is written twice (line 7)
make: *** [Makefile:30: evals-check] Error 1

$ make evals-check
category           draft  approved     total
...
total                  0         0         0
```

### The README's `where`

Copied from `evals/README.md` into an eval, loaded, and run on the connected lake with `gross_billed_revenue` by country. Only Germany comes back:

```text
where: ["{{ Dimension('revenue__country_code') }} = 'DE'"]
[['revenue__country_code', 'gross_billed_revenue'], [['DE', 51238.42]]]
```

## Acceptance criteria

| Criterion | | Evidence |
|---|---|---|
| Every rule above is enforced and tested | ✅ | "Repeated keys", `tests/test_spec.py::test_rejects_a_key_written_twice`, `tests/test_spec.py::test_rejects_an_invalid_golden_eval`; the other rules in round 1 |
| `make evals-check` prints the counts and fails on an invalid file | ✅ | "The command", `tests/test_spec.py::test_evals_check_prints_the_counts_and_fails_on_an_invalid_file` |

## Findings

None. All three findings of round 1 are fixed.

## Not checked

- Whether #13, #14, #15 and #54 can really use the model: they aren't built.
- The experiment references: the lake has no visitors (metrics-platform#77).
- A list tagged `!!map` stops the check with a traceback instead of a message. It still fails, and nobody writes that by hand, so it isn't a finding.
