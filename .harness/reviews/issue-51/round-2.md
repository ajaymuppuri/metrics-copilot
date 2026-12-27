# Review of #51, round 2

## Verdict

**Passed, 0 must-fix.** The must-fix and the three suggestions of round 1 are fixed, and the merges of #84 and `main` lost nothing.

Scope: what changed since round 1 (`8dfcf48..02d9879`). The rest was reviewed in [round 1](https://github.com/ajaymuppuri/metrics-copilot/blob/02d9879c06793f3d05c8c39d25628effd38ba508/.harness/reviews/issue-51/round-1.md).

## Change map

| File | What changed since round 1 |
|---|---|
| `evals/golden/net-revenue-early-november-sales.yaml`, `revenue-early-november-finance.yaml` | `why`: a lost chargeback counts on the card payment's date |
| `evals/golden/sales-revenue-early-november-finance.yaml` | `why`: "without one-off purchases" |
| `packages/evals/judge.py` | One rule for every eval that expects no question |
| `packages/evals/spec.py`, `tests/test_spec.py`, `evals/README.md` | An eval in `evals/behaviour/` can't have a `user` |
| `packages/copilot/server.py` | `ASK`: the exception needs **every** team in `named_teams` to be an ordinary word (left over from #84) |
| Merges `6687351`, `02d9879` | No conflicts and no manual edits. #84's files are the same as on `main`, except `server.py` (`ASK`) |

## Flow

```mermaid
flowchart TD
  A["get_context names teams"] --> B{"every named team only an ordinary word? (changed)"}
  B -- "yes: revenue growth" --> C{"if_ordinary_word given?"}
  C -- yes --> D["use it, state the assumption"]
  C -- no --> E["ask"]
  B -- "no: what would Sales report" --> F{"ask_back"}
  F -- true --> E
  F -- false --> G["the named team's reading"]
  H["eval file with a user"] --> I{"in evals/behaviour/? (new)"}
  I -- yes --> X["EvalError"]
  I -- no --> J{"user in users.yaml?"}
  J -- no --> X
  J -- yes --> K["asked as that user"]
```

## Tests

| Test file | Passed | Failed | Skipped |
|---|---|---|---|
| `tests/test_spec.py` | 45 | 0 | 0 |
| `tests/test_run.py` | 58 | 0 | 0 |
| `tests/test_judge.py` | 37 | 0 | 0 |
| `tests/test_profile.py` | 10 | 0 | 0 |
| `tests/test_copilot.py` | 4 | 0 | 0 |
| `tests/`, 11 other files | 197 | 0 | 0 |
| `deployments/.../test_context_lake.py` | 68 | 0 | 0 |
| `deployments/.../test_copilot_lake.py` | 20 | 0 | 0 |
| `deployments/.../`, 8 other files | 34 | 0 | 0 |

Every part of `make test`, run at the same time: lint and README check passed, 473 tests passed, none skipped, references `24 passed, 0 failed, 1 rule`.

## Acceptance criteria

| Criterion | | Evidence |
|---|---|---|
| Five drafts, none approved | ✅ | "The five evals" in the report: all `draft`, no `reviewed_on` |
| Each with a derivation (`why`) | ✅ | "Every `why`" in the report: each sentence matches metrics-platform's definitions |
| No expected value from Claude's or the server's output | ✅ | The files hold reference queries only, no numbers |

The issue's other points (unknown `user`, one server per user, no user means no team, `SERVER=platform`) passed in round 1; their code didn't change and their tests pass.

## What I ran

### The five evals

The real server over stdio, from `mcp_server` and `as_user`, on a graph built from this head, with `COPILOT_USER=sales-user` in the shell. `get_context` on each question:

```text
net-revenue-early-november-sales      sales-user    draft  matches net_revenue, no glossary entry
revenue-early-november-finance        finance-user  draft  use net_revenue, ask_back false
revenue-early-november-product        product-user  draft  ask_back true, no use
revenue-early-november-sales          sales-user    draft  use gross_billed_revenue, ask_back false
sales-revenue-early-november-finance  finance-user  draft  named_teams [sales], ask_back false, if_ordinary_word net_revenue
```

### Every `why`

Checked against metrics-platform at the pinned commit `70671bd`: `_daily_revenue.yml`, ADR-0008 and `core_metrics_revenue_events.sql`.

| Sentence | Source |
|---|---|
| Net: billed plus purchases, minus discounts, credits, refunds, lost chargebacks | `expr` of `net_revenue` |
| Each on its own date, a lost chargeback on the card payment's | `event_date` in the semantic model; ADR-0008, "Metrics" |
| Gross billed: invoice lines before discounts and the rest, on the invoice date, without purchases | `gross_billed_eur`, and `event_date` of `invoice_line` |
| Finance has net, Sales has gross billed, Product has none | `glossary.yaml` |
| The two differ for these days | The numbers below |

The metrics for 1 to 3 November 2026, through metrics-platform's own service:

```text
gross_billed_revenue 71030.79 + purchases 36.99 - discounts 1843.40 - credits 17.73 - refunds 0.00 - lost_chargebacks 10.00
= 69196.65 = net_revenue
```

### `ASK` with "every team"

```text
"What would Sales report as revenue growth?"  finance-user  ask_back true, named_teams [growth, sales], if_ordinary_word net_revenue
"Revenue growth in November 2026?"            finance-user  ask_back true, named_teams [growth],        if_ordinary_word net_revenue
```

In the first, Sales is really meant, so the exception no longer applies and Finance's reading is no longer the instruction. `ask_back: true` then lets Claude ask, and `TEAMS` tells it to use Sales' reading. Neither gives a Finance number for Sales. The second still uses net revenue, as before.

### A behaviour eval with a `user`

```text
behaviour/x.yaml: a behaviour eval has no user: a user belongs to one deployment
```

### The merges

`git show --remerge-diff` is empty for `6687351` and `02d9879`. `git diff origin/main HEAD -- . ':!.harness'` holds #51's change and the `ASK` line only.

### One failure of my own making

`test_ctrl_c_says_at_once_that_it_waits` failed once when I ran pytest as a background job, where the shell makes it ignore Ctrl-C. In the foreground `tests/test_run.py` gives 58 passed.

## Findings

None. All five threads of round 1 and #84's thread on `ASK` are settled.

## Not checked

- `make eval`, `make ask` and `make judge-check` use Ajay's plan. So how Claude answers the five, how it follows the new `ASK`, and how the real judge scores with the new rule are untested.
