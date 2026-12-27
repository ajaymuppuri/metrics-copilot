# Review of #50, round 1

## Verdict

**Changes needed, 1 must-fix.** Every expected value in the issue comes out right, but the entry that says `ask_back: false` with `use` still tells Claude "Ask which one is meant." in `why`. The fix is two lines and changes nothing without a user.

Scope: only this issue's change, `origin/build/issue-49-profile...2358779`.

## Change map

| File | What it does now |
|---|---|
| `deployments/metrics-platform/glossary.yaml` | "revenue": `net_revenue` for `finance`, `gross_billed_revenue` for `sales` |
| `packages/copilot/ingest/glossary.py` | A reading may have `teams`; an unknown team, or one team on two readings, fails the build |
| `packages/copilot/graph.py` | `edges.properties` (JSON); the glossary is read after the other nodes are in the new graph |
| `packages/copilot/context.py` | `get_context(..., team)`: `use` and `assumption`, or `named_teams`; "<team> team" takes its words |
| `packages/copilot/server.py` | Passes the profile's team in; one more paragraph of instructions |
| `docs/` | README, claude-setup, ADR-0003's status, new ADR-0029, index |
| `tests/test_graph.py`, 3 lake test files | The issue's table, named teams, both build failures, the new column, one run over stdio |

## Flow

```mermaid
flowchart TD
  Q["get_context(question)"] --> S["server adds the profile's team (new)"]
  S --> L{"graph readable?"}
  L -- "no, or no properties column" --> E["graph_unavailable: run make graph"]
  L -- yes --> M["longest phrase first; '<team> team' takes its words (new)"]
  M --> N{"metric named?"}
  N -- yes --> R1["the metric, no glossary entry"]
  N -- "no: a term" --> T{"user has a team, and the term has team readings? (new)"}
  T -- no --> R2["as before"]
  T -- yes --> O{"another team named? (new)"}
  O -- yes --> R3["named_teams, all readings; ask_back if one has none"]
  O -- no --> U{"reading for the user's team? (new)"}
  U -- no --> R2
  U -- yes --> R4["use, assumption, ask_back: false; why still says 'Ask'"]
```

## Tests

| Test file | Passed | Failed | Skipped |
|---|---|---|---|
| `deployments/.../test_context_lake.py` | 31 | 0 | 0 |
| `deployments/.../test_copilot_lake.py` | 20 | 0 | 0 |
| `deployments/.../test_graph_lake.py` | 9 | 0 | 0 |
| `deployments/.../` 7 other files | 25 | 0 | 0 |
| `tests/test_graph.py` | 10 | 0 | 0 |
| `tests/` 15 other files | 330 | 0 | 0 |

All parts of `make test`, run at the same time: lint and README check passed, `188 + 152 + 45 + 40 = 425 passed`, none skipped, references `19 passed, 0 failed, 1 rule`.

## What I ran

### Over stdio

`COPILOT_USER=<user>`, the real server, `get_context` (readings left out):

```text
[finance-user] What was our revenue?
  ask_back: false, use: net_revenue
  why: "... neither is the obvious meaning. Ask which one is meant."
  assumption: "Using Finance's definition of revenue, net_revenue, because you're in Finance."
[sales-user] What was our revenue?
  ask_back: false, use: gross_billed_revenue, why: "... Ask which one is meant."
  assumption: "Using Sales's definition of revenue, gross_billed_revenue, because you're in Sales."
[product-user] What was our revenue?                 ask_back: true
[none]         What was our revenue?                 ask_back: true
[product-user] What were our sales in November?      ask_back: false, named_teams: [sales]
[finance-user] What was our revenue growth in November?  ask_back: true, named_teams: [growth]
```

### My questions

```text
finance  What would Sales report as revenue?              ask_back false, named [sales]
finance  What would Product call revenue?                 ask_back true,  named [product]
sales    What was net revenue?                            metric:net_revenue, no glossary
finance  How would Sales, Growth and Product each count revenue?  true, named [growth, product, sales]
finance  Would Finance and Sales agree on revenue?        false, named [sales]
finance  What does Finance call revenue?                  use net_revenue
finance  Sales, I mean SALES, what's their revenue?       false, named [sales] (once)
finance  What's the SALES TEAM'S revenue?                 false, named [sales]
sales    What is the Finance team's revenue?              false, named [finance]
finance  What was our turnover?                           use net_revenue
sales    Revenue by org                                   org unchanged; revenue: use gross_billed_revenue
finance  How many conversions did Product get?            conversion unchanged, ask_back false
finance  What was gross billed revenue for Sales?         metric:gross_billed_revenue, no glossary
finance  What was our revenue growth in November?         true, named [growth]
finance  What was revenue by product?                     true, named [product]
finance  Show month over month growth in revenue          true, named [growth]
```

### Without a user

I exported the base branch, built its graph with its own code, and compared `get_context` on both branches.

```text
30 questions compared (20 golden, 10 of mine)
differ: "How did the sales team do on refunds?", "How did the sales team do?"
```

Only the phrase ADR-0029 changes on purpose differs. The golden questions are all the same.

### Build failures

```text
teams: [marketing]       ValueError term:revenue: not a team: marketing, in .../bad.yaml
teams: [Finance]         ValueError term:revenue: not a team: Finance, in .../bad.yaml
finance on two readings  ValidationError ... a team is on more than one reading
```

The old graph stayed as it was each time, with no temporary file left.

### The graph

`can_mean` holds `{"teams": ["finance"]}`, `{"teams": ["sales"]}` and four `{"teams": []}`. Every other edge holds `{}`. A graph without the column answers `graph_unavailable` and "Run `make graph` in ...".

### The proposed fix, in a copy outside the repo

```text
without a user: all 30 results identical to this branch
finance "revenue"        ask_back false, no why
product "revenue"        ask_back true, why kept
finance "conversion for Sales"  conversion keeps its why
```

## Acceptance criteria

| Criterion | | Evidence |
|---|---|---|
| `finance-user`: `net_revenue`, no question, names Finance | ✅ | "Over stdio"; `test_a_team_with_a_reading_gets_its_own` |
| `sales-user`: `gross_billed_revenue`, no question, names Sales | ✅ | "Over stdio"; `test_get_context_answers_for_the_users_team` |
| `product-user` and no user: `ask_back: true`, both readings, no `use` | ✅ | "Over stdio"; `test_without_a_reading_for_the_team_it_is_asked` |
| Finance, "What would Sales report as revenue?": `named_teams: ["sales"]`, both readings, no `use` | ✅ | "My questions"; `test_another_team_named_leaves_the_reading_open` |
| "What would Product call revenue?": `ask_back: true` | ✅ | "My questions"; same test |
| Sales, "What was net revenue?": `net_revenue` first, no other `use` | ✅ | "My questions"; `test_a_metric_named_wins_over_the_team` |
| Unknown team, or one team on two readings, fails the build | ✅ | "Build failures"; `test_a_wrong_team_in_the_glossary_fails_the_build` |
| #23's tests still pass without a user | ✅ | `test_context_lake.py`; "Without a user" |
| Ajay has confirmed which team means which metric | ❌ | Open: his to confirm on this PR |

## Findings

1. **[must-fix]** `packages/copilot/context.py:226`: `why` contradicts `ask_back: false`. Drop `why` when the team rules turn the question off.
2. **[design-question]** `packages/copilot/context.py:137`: "revenue growth" and "revenue by product" are read as naming a team, so a Finance or Sales user is asked although their team has a reading.
3. **[design-question]** `packages/copilot/context.py:145`: a Product user's "What were our sales in November?" now gives `ask_back: false`, with no `use` and no assumption. Before, it was asked.

Both design questions follow the issue's text. They don't block this round, but they are Ajay's to decide.

Checked and fine: ADR-0029 is accurate and needed, as it records a new matching rule. The instructions are short and don't contradict the older rules. I found no simpler version that meets the same criteria.

## Not checked

- How Claude acts on these results: no eval run (it uses Ajay's plan, #27), so whether `why` really makes it ask is a judgement from reading, not a measurement.
- Claude Desktop (#26).
