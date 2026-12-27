# Review of #51, round 1

## Verdict

**Changes needed, 1 must-fix.** The code does what the issue asks. The `why` of the two net revenue evals gives the wrong date for lost chargebacks, and these three days hold one where that matters.

Scope: only this issue's change, `b7d56cc...bce8896`.

## Change map

| File | What it does now |
|---|---|
| `deployments/metrics-platform/evals/golden/` (5 new files) | The same question as Finance, Sales and Product, Sales' figure asked by Finance, and net revenue asked by Sales. All drafts, no numbers |
| `packages/copilot/profile.py` | `users()` reads `users.yaml`; the server and the eval loader share it |
| `packages/evals/spec.py` | Optional `user`; one that isn't in `users.yaml` is an error |
| `packages/evals/agent.py` | `as_user` sets `COPILOT_USER` in a copy of the server's entry |
| `packages/evals/run.py` | One server entry per eval's user; `SERVER=platform` skips evals with a `user` |
| `packages/evals/report.py` | `skipped` in `results.json`, listed at the top of the report |
| `packages/evals/judge.py` | The judge is told the `user`; one more sentence in the rubric |
| `tests/` (5 files) | A test for each of these, and a thirteenth judge case |
| `docs/claude-setup.md`, `evals/README.md` | `user`, the skipping and the rubric |

## Flow

```mermaid
flowchart TD
  A["make eval"] --> B["load_evals"]
  B --> C{"user in users.yaml? (new)"}
  C -- no --> X["EvalError, nothing runs"]
  C -- "yes, or no user" --> D["ONLY, DRAFTS, LIMIT"]
  D --> E{"SERVER=platform and a user? (new)"}
  E -- yes --> F["skipped: printed, results.json, report (new)"]
  E -- no --> G{"eval has a user? (new)"}
  F -- "none left" --> Y["exit 1: No evals to run"]
  G -- yes --> H["server with COPILOT_USER=user (new)"]
  G -- no --> I["server with COPILOT_USER empty"]
  H --> J["grade, then the judge, told the user (new)"]
  I --> K["grade, then the judge, same message as before"]
```

## Tests

| Test file | Passed | Failed | Skipped |
|---|---|---|---|
| `tests/test_spec.py` | 44 | 0 | 0 |
| `tests/test_run.py` | 58 | 0 | 0 |
| `tests/test_judge.py` | 37 | 0 | 0 |
| `tests/test_profile.py` | 10 | 0 | 0 |
| `tests/test_report.py` | 33 | 0 | 0 |
| `tests/`, 11 other files | 165 | 0 | 0 |
| `deployments/.../test_context_lake.py` | 53 | 0 | 0 |
| `deployments/.../test_copilot_lake.py` | 20 | 0 | 0 |
| `deployments/.../`, 8 other files | 34 | 0 | 0 |

Every part of `make test`, run at the same time: lint and README check passed, 454 tests passed, none skipped, last line `24 passed, 0 failed, 1 rule`.

## Acceptance criteria

| Criterion | | Evidence |
|---|---|---|
| Five drafts, none approved | ✅ | "Net and gross" below: five evals with a `user`, all `draft` |
| Each with a derivation (`why`) | ❌ | Two give the wrong date for lost chargebacks: must-fix 1 |
| No expected value from Claude's or the server's output | ✅ | The files hold reference queries only; the metrics match the platform's definitions |
| An unknown `user` is rejected | ✅ | `tests/test_spec.py::test_a_user_is_one_of_the_deployments`, `::test_without_a_users_file_no_user_is_known` |
| Finance and Sales start servers with different teams | ✅ | "A server per user" below; `tests/test_run.py::test_each_eval_asks_as_its_user` |
| No `user` means no team, whatever the shell holds | ✅ | "A server per user" (`revenue-november`, with `COPILOT_USER=sales-user` in the shell) |
| `SERVER=platform` skips the evals with a user | ✅ | "Skipping" below; `tests/test_run.py::test_the_platforms_server_skips_the_evals_with_a_user` |
| Judge: asking although the team settles it scores 0.0, with a case | ✅ | Rubric and case are there, and the message is unchanged for evals without a user. The real judge wasn't run |
| `evals/README.md` | ✅ | Fields, options and rubric tables |

## What I ran

### Net and gross, 1 to 3 November 2026

The references through metrics-platform, then the same from the Parquet files of `core_metrics.daily_revenue`, read only:

```text
net-revenue-early-november-sales      sales-user    draft  69196.65
revenue-early-november-finance        finance-user  draft  69196.65
revenue-early-november-sales          sales-user    draft  71030.79
sales-revenue-early-november-finance  finance-user  draft  71030.79
revenue-early-november-product        product-user  draft  (differ)

date        billed    purchases  discounts  credits  refunds  lost chargebacks
2026-11-01  54760.29       0.00    1820.70     0.00     0.00             10.00
2026-11-02  10070.66      15.00       3.72     0.00     0.00              0.00
2026-11-03   6199.84      21.99      18.98    17.73     0.00              0.00
gross 71030.79, net 69196.65
```

They differ by 1,834.14 EUR, so Product's `ask_back` is right.

The lost chargeback of 10.00 in the landing files:

```text
cb_inv_20261101_017_1_20261101  payment_date 2026-11-01  status_date 2026-12-27  lost  10.00
```

### A server per user

The real server over stdio, started from `mcp_server` and `as_user`, with `COPILOT_USER=sales-user` in the shell. `get_context` on each eval's question:

```text
revenue-early-november-finance        finance-user  use net_revenue, ask_back false
revenue-early-november-sales          sales-user    use gross_billed_revenue, ask_back false
revenue-early-november-product        product-user  ask_back true
sales-revenue-early-november-finance  finance-user  named_teams [sales], ask_back false, if_ordinary_word net_revenue
net-revenue-early-november-sales      sales-user    matches net_revenue, no glossary entry
revenue-november                      (none)        ask_back true
```

### Skipping, `ONLY`, `LIMIT` and an older run

`evals.run.main` with the calls of Claude and the platform replaced, in a temporary folder. Evals a and d have a user, b and c don't:

```text
SERVER=platform             exit 0   runs b, c; "Skipped, as they ask as a user, ...: 2: a, d."
SERVER=platform ONLY=a,b    exit 0   runs b; partial; skipped: a
SERVER=platform ONLY=a      exit 1   "skipped 1 with a user ...", "No evals to run."
SERVER=platform LIMIT=2     exit 0   runs b; partial; skipped: a (LIMIT counts before the skipping)
SERVER=platform LIMIT=1     exit 1   "No evals to run."
```

`eval-compare` of a `results.json` without the `skipped` field against a new one: it loads, compares b and c, and says `Not compared, only in B: a, d`.

### The judge's message

The old and the new `_prompt` on the 13 cases: the same for the 12 without a `user`. The system prompt is one for all evals, so its new sentence reaches those too.

## Findings

**Must-fix**

1. `deployments/metrics-platform/evals/golden/net-revenue-early-november-sales.yaml:13` and `revenue-early-november-finance.yaml:14`: "lost chargebacks, on the day of each" is wrong. A lost chargeback counts on the original card payment's date (`_daily_revenue.yml`, metrics-platform's ADR-0008). In these three days it matters: the 10.00 EUR taken off on 1 November was lost on 27 December, so by this `why` it wouldn't count. The approved net revenue evals say it right: "(a lost chargeback on the card payment's date)". Fix: add those words to both.

**Suggestions**

2. `packages/evals/judge.py:107`: "With a `user`, this holds although the readings' numbers differ" can be read as "without a user it doesn't hold then". The rule was, and should stay, the same for every eval that expects no question. For example: "asks which reading is meant, even when the readings' numbers differ: the question's own words or the `user`'s team settle it."
3. `packages/evals/spec.py:212`: an eval in `evals/behaviour/` may have a `user`, though those hold for any data platform and a user exists in one deployment only. With a second deployment, that eval fails to load there. Refuse it, as a `reference` is refused, or say so in `evals/README.md`.
4. `deployments/metrics-platform/evals/golden/sales-revenue-early-november-finance.yaml:15`: the other Sales eval says "without one-off purchases" and this one doesn't. These days have 36.99 EUR of purchases, so it is part of why net revenue would be wrong.

**Checked, no finding**

- The judge doesn't have to work out a team from `finance-user`: the rubric says the team was known and settles it. Product's question back is graded by the `ask_back` part of the rubric, which didn't change.
- `packages/` names no deployment and no team. `as_user`, `users()` and `skipped` are each a few lines; I found no simpler way that meets the issue.

## Not checked

- `make eval`, `make ask` and `make judge-check`: they use Ajay's plan. So how the real judge scores the new case, and whether Claude answers the five as expected, is untested.
- CI: the PR conflicts with `main` in files of #84, and GitHub starts no pull request workflow in that state. There is no `test` check on the reviewed head.
