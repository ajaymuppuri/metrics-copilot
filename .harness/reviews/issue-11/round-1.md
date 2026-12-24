# Review of #11, round 1

## Verdict

**CHANGES NEEDED**, 1 must-fix. The format holds what #13 to #16 and #54 need, and every rule the issue lists has a test that fails without it. But a key written twice gets past those rules: a golden eval with two kinds of reference, which the issue says to reject, loads without a word.

Reviewed head: `e246b7b`.

## Change map

| File | What it does now |
|---|---|
| `packages/evals/spec.py` | New. The pydantic model of an eval, `load_evals()` for both folders, and the counts behind `make evals-check` |
| `tests/test_spec.py` | New. 36 tests of the format, the loader, the command and the README's examples |
| `Makefile` | `make evals-check`; `make lint` runs it first |
| `evals/README.md` | New. Fields, kinds of reference, one example per behaviour |
| `docs/decisions/0018-eval-format.md`, `docs/decisions/README.md` | New ADR and its index line |
| `AGENTS.md`, `docs/README.md` | The two folders, `make evals-check` |
| `deployments/metrics-platform/evals/golden/.gitkeep`, `evals/behaviour/.gitkeep` | The empty folders |
| `.github/workflows/ci.yml` | The cache key also covers `packages/evals/platform.py` (suggested in #10's round 4) |
| `tests/test_platform.py` | A blank line, for ruff's import order |

## Flow

Everything here is new.

```mermaid
flowchart TD
  A["make lint"] --> B["make evals-check"]
  B --> C{"Deployment folder exists?"}
  C -- no --> X["Message, exit 1"]
  C -- yes --> D["load_evals: golden, then behaviour folder"]
  D --> E{"File name already seen?"}
  E -- yes --> P["Add to problems"]
  E --> F["YAML to dict: a repeated key is lost here (must-fix 1)"]
  F --> G{"Eval model: fields, one kind, kind fits behaviour, status and date"}
  G -- no --> P
  G -- yes --> H{"id is the file name, reference fits the folder"}
  H -- no --> P
  H -- yes --> I["Eval, reference always a list"]
  P --> Q["EvalError naming every bad file, exit 1"]
  I --> J["Counts by category and status"]
```

## Tests

| File | Passed | Failed | Skipped |
|---|---|---|---|
| `tests/test_spec.py` | 36 | 0 | 0 |
| `tests/test_platform.py` | 9 | 0 | 0 |
| `tests/test_checkout_platform.py` | 6 | 0 | 0 |
| `tests/test_project.py` | 2 | 0 | 0 |
| `deployments/metrics-platform/tests/test_lake.py` | 3 | 0 | 0 |

`make test`: `56 passed in 2.26s`. CI on `e246b7b`: `test` succeeded, 56 passed, none skipped.

In a copy, I took out 13 checks of `spec.py` one at a time. The tests caught 12. The one they missed is `differ` needing two metrics (suggestion 2).

## What I ran

### Eight of #16's evals

Written in a temporary folder: numbers 1, 3, 4, 11, 14, 15, 16 and 18, so all five kinds.

```text
category           draft  approved     total
metric                 3         0         3
experiment             1         0         1
trap                   3         0         3
out_of_scope           1         0         1
total                  8         0         8
```

The four `metrics` references then ran on the connected lake, straight from the loaded model (`model_dump_json()` into `MetricQuery`), and each returned rows:

```text
billed-by-tier [['revenue__plan_tier', 'gross_billed_revenue'], 3]
chargeback-fees [['chargeback_fees'], 1]
net-revenue-november [['net_revenue'], 1]
net-revenue-org-a-germany [['net_revenue'], 1]
```

### A key written twice

```text
ACCEPTED dup reference, two kinds -> draft [{'experiment': 'pricing_button_text'}]
ACCEPTED dup status, draft then approved -> approved
ACCEPTED dup where, org then country -> draft where: ["revenue__country_code = 'DE'"]
```

### Other bad files

Rejected with a clear message: an empty file, a list, two documents in one file, `reference: null`, `metrics: null`, a `where` that isn't a list, an empty date, a time in `reviewed_on`, a Python tag and a file that isn't UTF-8. Accepted: a `start` after `end`, which #54's "no rows" will catch.

### The command

```text
$ make evals-check DEPLOYMENT_DIR=<temporary folder with a broken mrr.yaml>
.../golden/mrr.yaml: Value error, a not_certified reference doesn't fit behaviour answer
make: *** [Makefile:30: evals-check] Error 1

$ make evals-check DEPLOYMENT=nope
No deployment folder: deployments/nope
make: *** [Makefile:30: evals-check] Error 1
```

## Acceptance criteria

| Criterion | | Evidence |
|---|---|---|
| Every rule above is enforced and tested | ❌ | Each rule has a test in `tests/test_spec.py`, but two kinds of reference load when `reference` is written twice ("A key written twice") |
| `make evals-check` prints the counts and fails on an invalid file | ✅ | "Eight of #16's evals", "The command", `tests/test_spec.py::test_evals_check_prints_the_counts_and_fails_on_an_invalid_file` |

## Findings

### Must-fix

1. **`packages/evals/spec.py:161`: a key written twice silently keeps the last one.** Why it blocks and isn't a suggestion:
   - The issue rejects a golden eval with two kinds of reference. With `reference:` written twice it loads, and keeps the second.
   - `status: draft` followed by `status: approved` and a date counts as approved. The status is what keeps unreviewed evals out of the score (ADR-0009).
   - A second `where:` drops the first filter, so the reference is a different query from the one Ajay reads. Nothing later notices: #54 only sees a query that runs.

   Fix: a `yaml.SafeLoader` subclass whose `construct_mapping` raises `ValueError` on a repeated key, used in `_load`, and a test with a repeated `reference` and a repeated key inside a reference. I tried it in a copy: about 8 lines, all three files above are rejected, and the 36 tests still pass.

### Suggestions

1. **`evals/README.md:34`: show a `where`.** Filters use MetricFlow's form, `"{{ Dimension('revenue__country_code') }} = 'DE'"`, in quotes because of the braces. The README has no example, and `make evals-check` accepts any text. I wrote it wrong myself at first. #16's number 3 needs it.
2. **`packages/evals/spec.py:70`: `differ` needing two metrics has no test.** Removing `min_length=2` leaves all tests passing. One more row in `test_rejects_an_invalid_golden_eval` covers it.

### Design questions

None.

## Not checked

- Whether #13, #14, #15 and #54 can really use the model: they aren't built. I read their issues against it and ran four references by hand.
- The experiment references: the lake has no visitors (metrics-platform#77).
