# Review of #50, round 2

## Verdict

**Changes needed, 1 must-fix.** Round 1's points are fixed, the merge lost nothing, and all 25 cells of the table are as intended. But "sales" said twice still counts as naming the Sales team, so a Product or Growth user isn't asked which of two amounts they mean.

Scope: what changed since round 1 (b7d56cc, b044e3f, 0a08733), up to 0f9fd59.

## Change map

| File | What it does now |
|---|---|
| `packages/copilot/context.py` | No `why` when a team rule turns the question off; `if_ordinary_word`; a team's name that alone gave the term isn't counted (only if said once: the must-fix) |
| `packages/copilot/server.py` | One more sentence of instructions, on `if_ordinary_word` |
| `packages/copilot/graph.py`, `ingest/glossary.py` | Merged: the glossary gets the graph's nodes (#79) and its teams (#50) |
| `deployments/metrics-platform/glossary.yaml` | Teams on "revenue"; 4 more uncertified names, 2 more wordings |
| `docs/` | README merged; claude-setup and ADR-0029 describe the new rules |
| `test_context_lake.py`, `tests/test_graph.py` | The 5 x 5 table; both features' build failures |

## Flow

```mermaid
flowchart TD
  Q["get_context, with the user's team"] --> M["longest phrase first; '&lt;team&gt; team' and uncertified names take their words"]
  M --> N["not_certified, for uncertified names"]
  M --> T{"term with team readings, user with a team?"}
  T -- no --> R0["as before"]
  T -- yes --> G{"the term's only word is a team's name? (new)"}
  G -- "yes, said once" --> X["that word names no team (new)"]
  G -- "yes, said twice" --> BUG["still names the team: must-fix"]
  G -- no --> O{"another team named?"}
  X --> O
  BUG --> R1
  O -- yes --> R1["named_teams; if_ordinary_word when the user's team has a reading (new)"]
  O -- no --> U{"reading for the user's team?"}
  U -- yes --> R2["use, assumption, ask_back: false, no why (new)"]
  U -- no --> R3["asked, as before"]
```

## The 5 x 5 table, as I got it

Each cell: `use` / `ask_back` / `named_teams` / `if_ordinary_word`'s `use`. "net" is `net_revenue`, "gross" is `gross_billed_revenue`, "-" is absent.

| Question | finance | sales | growth | product | no user |
|---|---|---|---|---|---|
| What was our revenue growth? | - / true / growth / net | - / true / growth / gross | - / true / - / - | - / true / growth / - | - / true / - / - |
| What was revenue by product? | - / true / product / net | - / true / product / gross | - / true / product / - | - / true / - / - | - / true / - / - |
| What were our sales in November? | net / false / - / - | gross / false / - / - | - / true / - / - | - / true / - / - | - / true / - / - |
| What would Sales report as revenue? | - / false / sales / net | gross / false / - / - | - / false / sales / - | - / false / sales / - | - / true / - / - |
| How did the sales team do on refunds? | no term, `refunds` | no term, `refunds` | no term, `refunds` | no term, `refunds` | no term, `refunds` |

## Tests

| Test file | Passed | Failed | Skipped |
|---|---|---|---|
| `deployments/.../test_context_lake.py` | 63 | 0 | 0 |
| `deployments/.../test_copilot_lake.py` | 20 | 0 | 0 |
| `deployments/.../test_graph_lake.py` | 9 | 0 | 0 |
| `deployments/.../`, 7 other files | 25 | 0 | 0 |
| `tests/test_graph.py` | 13 | 0 | 0 |
| `tests/`, 15 other files | 330 | 0 | 0 |

All parts of `make test`, run at the same time: 460 passed, none skipped; lint and README check passed; references `19 passed, 0 failed, 1 rule`.

## What I ran

`get_context` on a graph built outside the worktree from this branch, and the real server over stdio.

### The issue's table

```text
What was our revenue?           finance  use net_revenue, ask_back false, "Using Finance's definition of revenue, net_revenue, because you're in Finance."
                                sales    use gross_billed_revenue, ask_back false, "Using Sales's definition ..."
                                growth, product, nobody   ask_back true, both readings, no use
What would Product call revenue?  finance, sales, growth, product, nobody   ask_back true, no use
What was net revenue?           everyone   matches [net_revenue], no glossary entry
```

### The must-fix, over stdio

```text
"What were our sales in November compared with sales in October?"
[finance-user] {"ask_back": false, "named_teams": ["sales"], "if_ordinary_word": {"use": "net_revenue", ...}}
[product-user] {"ask_back": false, "named_teams": ["sales"]}      (growth: the same)
[nobody]       {"ask_back": true}
"What were our sales in November?"
product        {"ask_back": true}
```

### Uncertified names together with teams

```text
What is the sales team's MRR?       finance, nobody: matches [], not_certified [monthly recurring revenue]
What were our revenue and our MRR?  finance: use net_revenue, not_certified [monthly recurring revenue]
                                    nobody:  ask_back true,   not_certified [monthly recurring revenue]
What was net revenue churn?         finance, nobody: matches [], not_certified [net revenue churn]
What was gross revenue churn?       matches [], not_certified [gross revenue churn]
What was revenue retention?         matches [], not_certified [revenue retention]
Average revenue per customer        matches [], not_certified [average revenue per account]
```

### Golden questions

The 20 golden questions without a user, on a graph and code from `origin/main` and from this branch, as JSON: `cmp` finds no difference.

### The merge

`git show --remerge-diff b044e3f`: all five conflicts keep both sides. Teams are checked against the new graph, uncertified names against the certified metrics, and both build failures are tested.

### The instructions, read as Claude would

- `ask_back` and `if_ordinary_word` don't contradict each other: "ask only when `ask_back: true`" is a limit, and the later sentence names its exception ("instead of asking, also when `ask_back` is true").
- A named team's own reading is covered by "If the user asks for another team's definition, use that reading and name the team".
- One gap: nothing covers an ordinary team name when there is no `if_ordinary_word` (the design question).

## Acceptance criteria

| Criterion | | Evidence |
|---|---|---|
| "What was our revenue?": finance `net_revenue`, sales `gross_billed_revenue`, with the assumption; product and nobody asked | ✅ | "The issue's table"; `test_context_lake.py::test_a_team_with_a_reading_gets_its_own`, `::test_without_a_reading_for_the_team_it_is_asked` |
| "What would Sales report as revenue?" as finance: no `use`, `named_teams: ["sales"]`, both readings | ✅ | The 5 x 5 table; `::test_what_each_team_gets` |
| "What would Product call revenue?": `ask_back: true` | ✅ | "The issue's table"; `::test_another_team_named_leaves_the_reading_open` |
| "What was net revenue?" as sales: `net_revenue`, no `use` of another metric | ✅ | "The issue's table"; `::test_a_metric_named_wins_over_the_team` |
| An unknown team, or a team on two readings, fails the build | ✅ | `tests/test_graph.py::test_a_wrong_team_in_the_glossary_fails_the_build` |
| Without a user, nothing changes | ✅ | "Golden questions": 20 of 20 identical to `origin/main` |
| Ajay has confirmed which team means which metric | ❌ | Waits for Ajay, on the PR |

## Findings

1. **[must-fix]** `packages/copilot/context.py:149`: a team's name that gave the term twice counts as naming the team, so Product and Growth aren't asked.
2. **[design-question]** `packages/copilot/server.py:76`: "our sales revenue" from a Product or Growth user isn't asked either.

All three round 1 threads are settled and resolved.

## Not checked

- Whether Claude follows the instructions: that needs an eval run, which spends Ajay's plan (#27).
- Claude Desktop (#26).
