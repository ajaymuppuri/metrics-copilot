# Review of #50, round 3

## Verdict

**Passed, 0 must-fix. Not an approval yet: Ajay confirms the readings and merges.** Round 2's must-fix is fixed: "sales" said twice no longer names the Sales team, so Product and Growth are asked. The new rule on asking works for every question with one team's name; one suggestion is about two names at once.

Scope: only what changed since round 2, `5b219b7..8c153cf`.

## Change map

| File | What it does now |
|---|---|
| `packages/copilot/context.py` | A team's name that alone gave the term isn't counted as naming the team, however often it is said |
| `packages/copilot/server.py` | The `if_ordinary_word` rule moved from `TEAMS` into `ASK`, so `get_context`'s description has it too; without `if_ordinary_word`, ask |
| `docs/decisions/0029-teams-in-a-question.md`, `docs/claude-setup.md` | Describe both |
| `deployments/metrics-platform/tests/test_context_lake.py` | The comparison question for all five; "How do Sales count sales?" now expects Finance's own reading |

## Flow

```mermaid
flowchart TD
  T["term with team readings, user with a team"] --> G{"a team's name alone gave the term? (new: however often)"}
  G -- yes --> X["it names no team"]
  G -- no --> O{"another team named?"}
  X --> O
  O -- no --> U{"reading for the user's team?"}
  U -- yes --> R2["use, assumption"]
  U -- no --> R3["asked"]
  O -- yes --> C{"Claude: only an ordinary word? (new: in ASK)"}
  C -- no --> R1["ask_back decides"]
  C -- yes --> I{"if_ordinary_word?"}
  I -- yes --> R4["use it, state its assumption"]
  I -- no --> R5["ask, also at ask_back: false (new)"]
```

## The table, as I got it

Each cell: `use` / `ask_back` / `named_teams` / `if_ordinary_word`'s `use`. "net" is `net_revenue`, "gross" is `gross_billed_revenue`, "-" is absent.

| Question | finance | sales | growth | product | no user |
|---|---|---|---|---|---|
| What was our revenue growth? | - / true / growth / net | - / true / growth / gross | - / true / - / - | - / true / growth / - | - / true / - / - |
| What was revenue by product? | - / true / product / net | - / true / product / gross | - / true / product / - | - / true / - / - | - / true / - / - |
| What were our sales in November? | net / false / - / - | gross / false / - / - | - / true / - / - | - / true / - / - | - / true / - / - |
| What were our sales in November compared with sales in October? | net / false / - / - | gross / false / - / - | - / true / - / - | - / true / - / - | - / true / - / - |
| What would Sales report as revenue? | - / false / sales / net | gross / false / - / - | - / false / sales / - | - / false / sales / - | - / true / - / - |
| How did the sales team do on refunds? | no term, `refunds` | no term, `refunds` | no term, `refunds` | no term, `refunds` | no term, `refunds` |

## Tests

| Test file | Passed | Failed | Skipped |
|---|---|---|---|
| `deployments/.../test_context_lake.py` | 68 | 0 | 0 |
| `deployments/.../test_copilot_lake.py` | 20 | 0 | 0 |
| `deployments/.../test_graph_lake.py` | 9 | 0 | 0 |
| `deployments/.../`, 7 other files | 25 | 0 | 0 |
| `tests/test_graph.py` | 13 | 0 | 0 |
| `tests/`, 15 other files | 330 | 0 | 0 |

All parts of `make test`, run at the same time: 465 passed, none skipped; lint and README check passed; references `19 passed, 0 failed, 1 rule`.

## What I ran

`get_context` on a graph built outside the worktree from this branch, and the real server over stdio.

### Over stdio

```text
"What were our sales in November compared with sales in October?"
finance-user  ask_back false, use net_revenue, "Using Finance's definition of revenue, net_revenue, because you're in Finance."
product-user  ask_back true
nobody        ask_back true
The new rule is in the instructions and in get_context's description, for all three.
```

### Around the fix

```text
How do Sales count sales?             finance: use net_revenue; sales: use gross_billed_revenue; growth, product, nobody: ask_back true
How did the sales team do on sales?   finance: named_teams [sales], if_ordinary_word net_revenue
What was our sales revenue?           growth, product: ask_back false, named_teams [sales], no if_ordinary_word: the new rule says ask
```

### Golden questions

The 20 golden questions without a user, on a graph and code from `origin/main` (c4e0944) and from this branch, as JSON: `cmp` finds no difference.

### The rule, read as Claude would

| Case | `ASK` says |
|---|---|
| Finance, "revenue growth" (`ask_back: true`) | Use `if_ordinary_word`: net |
| Product, "revenue growth" (`ask_back: true`) | Ask |
| Product, "our sales revenue" (`ask_back: false`) | Ask |
| Finance, "What would Sales report as revenue?" | Not an ordinary word: answer with Sales' reading, by `TEAMS` |
| Finance, "What would Product call revenue?" (`ask_back: true`) | Not an ordinary word: ask |
| Finance, "What would Sales report as revenue growth?" | **Unclear**: "growth" is an ordinary word, so use Finance's; `TEAMS` says Sales' (finding 1) |

"Only when", then "One exception", then "whatever `ask_back` says" is one rule without a contradiction, in both places.

```text
What would Sales report as revenue growth?      finance: ask_back true, named_teams [growth, sales], if_ordinary_word net_revenue
What would Sales report as revenue by product?  finance: ask_back true, named_teams [product, sales], if_ordinary_word net_revenue
```

### Docs and PR body

ADR-0029 and `docs/claude-setup.md` match the code. So do the two cases under "Different from the issue", the "our sales revenue" paragraph and the total of 465 tests in the PR body.

## Acceptance criteria

| Criterion | | Evidence |
|---|---|---|
| "What was our revenue?": finance net, sales gross, with the assumption; product and nobody asked | ✅ | `test_context_lake.py::test_a_team_with_a_reading_gets_its_own`, `::test_without_a_reading_for_the_team_it_is_asked` |
| "What would Sales report as revenue?" as finance: no `use`, `named_teams: ["sales"]`, both readings | ✅ | The table; `::test_what_each_team_gets` |
| "What would Product call revenue?": `ask_back: true` | ✅ | `::test_another_team_named_leaves_the_reading_open` |
| "What was net revenue?" as sales: `net_revenue`, no `use` of another metric | ✅ | `::test_a_metric_named_wins_over_the_team` |
| An unknown team, or a team on two readings, fails the build | ✅ | `tests/test_graph.py::test_a_wrong_team_in_the_glossary_fails_the_build` |
| Without a user, nothing changes | ✅ | "Golden questions": 20 of 20 identical to `origin/main` |
| Ajay has confirmed which team means which metric | ❌ | Waits for Ajay, on the PR |

## Findings

1. **[suggestion]** `packages/copilot/server.py:70`: "if a team in `named_teams` is only an ordinary word" also holds when another team is really meant. "What would Sales report as revenue growth?" from Finance then points to Finance's reading, against `TEAMS`. "If every team in `named_teams`" fixes it. Not blocking: `TEAMS` in the instructions still covers Sales, and the assumption shows which reading was used.

Both round 2 threads are settled and resolved.

## Not checked

- Whether Claude follows the rule: that needs an eval run, which spends Ajay's plan (#27).
- Claude Desktop (#26).
