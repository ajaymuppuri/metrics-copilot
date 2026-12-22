# PR #53, round 1 review

Reviewed head: c1148a0a375a810b8a83b09d8f1efc94760ee89e (branch claude/project-thread-j2sg4z).

Docs only: plans team-aware metric definitions (ADR-0015). 4 commits, 5 files.

## 1. Verdict

**APPROVE, 0 must-fix.** The checked statements hold, and the plan fits the non-negotiable rules. There are five wording suggestions for the docs. The issues have gaps too: fix I1 to I4 before their issues are built, because an implementer would run into them. None of them makes a statement in this PR false.

## 2. Change map

| File | What it does now |
|---|---|
| `docs/decisions/0015-team-aware-definitions.md` (new) | The asker's team picks the reading of an ambiguous term; user-to-team stub; how a term resolves; alternatives; consequences. |
| `docs/plan.md` | Team-aware definitions in Phase 1, with an issue table and one more "Done when" item. |
| `AGENTS.md` | The team list lives in metrics-platform; rule 4 says what a known team changes. |
| `docs/background/metrics-platform-summary.md` | Metric owners are teams since `047ce09`. |
| `docs/decisions/README.md` | Index row for 0015. |

## 3. Statements checked

| Statement | Evidence |
|---|---|
| Teams are `finance`, `growth`, `product`, `sales`, as dbt `groups` in `dbt/models/_teams.yml` | The file at `047ce09` has these four. ✓ |
| metrics-platform's Python reads the same file | `packages/metrics_api/teams.py` builds `Team` from `_teams.yml`. ✓ |
| Teams can be read from the manifest | A manifest built from that code has the groups with descriptions, and owners finance 8, growth 4, sales 3. ✓ |
| Every metric has a team owner; `product` owns none | 15 `owner:` lines in the two metric YAML files; same split in its ADR-0010. ✓ |
| #75 done, `047ce09`, 2026-12-22 | Issue closed; its PR #76 merged 2026-12-22T15:13:30Z as `047ce09`. ✓ |
| Its ADR-0010 is the matching decision | Accepted; same list, same split between owner and "which team means what". ✓ |
| Finance 4,633.89, Sales 5,202.99 | Worked out below; same as #16, #21 and #51. ✓ |
| Phase 1 grows from 9 issues to 14; #50 and #52 need Ajay | #19 to #27 plus #48 to #52, all sub-issues of #3; both say so. ✓ |
| Order: after the glossary, `get_context` and source rules, before #27 | #50 depends on #21, #23, #24, #49; #27 depends on #52. No cycle. ✓ |
| The planned server is local stdio | #22. ✓ |
| MCP's OAuth flow is for HTTP servers, not stdio | The installed MCP SDK (2.3.0) wires auth into its HTTP apps, and its stdio modules have none. I couldn't open the [specification page](https://modelcontextprotocol.io/specification/2025-11-25/basic/authorization) from here (blocked by the network), so this isn't checked against its text. |
| ADR format, number and index | All sections present. 0014 is used by open PR #47, so 0015 is right. ✓ |

**The two numbers, by hand** from metrics-platform's `tests/fixtures/revenue/` (EUR, each amount at its day's rate):

- Gross billed, 11-01: 49.00 + 49.00 + 53.10 + 53.10 + 8.79 + 4,990.00 = **5,202.99**. (USD 59 x 0.90 = 53.10; INR 799 x 0.011 = 8.79. a4's re-sent line of USD 59.00 wins over 95.00.)
- Net 11-01: 5,202.99 - 508.80 discounts - 53.10 lost chargeback = 4,641.09.
- Net 11-02: 20.00 + 23.00 purchases - 49.00 refund = -6.00. Net 11-03: INR 100 x 0.012 = -1.20.
- Net total: 4,641.09 - 6.00 - 1.20 = **4,633.89**.

**Is an accepted ADR contradicted?** No, but ADR-0003 is narrowed. It allows a question *only when* the numbers differ, and otherwise wants the likely reading with the assumption stated. ADR-0015 says a known team makes one reading likely, still states the assumption, and says openly that it refines ADR-0003. `AGENTS.md` rule 4 changes with it. See suggestion 1. ADR-0004, 0006, 0008, 0009, 0011 and 0012 are consistent with it.

## 4. What I ran

- `make test` and `make lint`: pass (both run only the Markdown link check).
- `git merge-tree` with `origin/main`: clean.
- `git merge-tree` with PR #47 (`origin/claude/project-thread-ml8a5a`): one conflict, in `docs/decisions/README.md`, where both add an index row. `docs/plan.md` merges on its own. The PR description already says this.
- `git diff --check`: clean. The `test` check on the reviewed head: success.

## 5. Must-fix

None.

## 6. Suggestions (non-blocking)

1. **ADR-0003 doesn't point to ADR-0015.** Someone who reads only 0003 misses the team case. Add "refined by ADR-0015" to its status line and index row.
2. **ADR-0015 line 29, "Without a user the server behaves as before"** is a little too strong. #50 changes the server's `instructions`, which every session gets, and stops "revenue" matching inside a longer name. "Without a user, no team is assumed" is safer.
3. **ADR-0015 line 28, the eval question has no period.** "What was our revenue?" gives 4,633.89 only if Claude takes all the data or November so far. Asked on the harness's date, 10 November, it could also mean last month, or draw a question about the period. Name the period in the question, here and in #51.
4. **ADR-0015 lines 21 to 26, one case is missing:** the user asks for the definition of a team that has none ("what would Product call revenue?"). Say what happens; asking back fits.
5. **ADR-0015 line 15 writes out the team names** just before saying this repo keeps no copy. As a dated record that is fine, but "at the time of writing" would stop it being read as the list.

## 7. Issue findings (not in the diff)

- **I1, #48 breaks #20's test.** #20 expects 9 ADR nodes (0001 to 0009). The commit #48 moves to has 10, with ADR-0010. #48 should list that test under its changes, or #20 should expect the count at the pinned commit.
- **I2, #48 and #50: `team_names()` during a build.** #48 says everything that needs the list calls it, and that it reads the team nodes. #19 builds into a temporary file and renames it at the end, so the glossary ingester in #50 would read the previous graph, or none. It should take the open connection. #50 should also say the glossary runs after dbt's ingester.
- **I3, #49: missing graph at startup.** Checking `users.yaml` against `team_names()` needs the graph when the server starts. #23 lets the server run without it and gives an error only in `get_context`. #49 should say which wins, with and without `COPILOT_USER`.
- **I4, #50: asking for another team's definition.** If a Finance user asks what Sales would report as revenue, `get_context` as written returns `use: net_revenue` and `ask_back: false`, and only the `instructions` tell Claude to do otherwise. Rule text alone is what `AGENTS.md` warns against. Have the tool recognise a team named in the question, or drop `use` then, and add a test. #51 covers it only as an eval.
- **I5, #49: "nothing else would change"** when real sign-in replaces the stub. ADR-0015 says that also means serving over HTTP. One HTTP server has many users, so the profile is resolved per request, not once at startup. Correct the acceptance criterion.
- **I6, #50 contradicts itself without a team.** It says the result is the same as before, and also that "revenue" inside "net revenue" no longer triggers the term. #23 doesn't say that today. The matching rule belongs in #23.
- **I7, #51 and the judge.** #14's rubric for "ask back not expected" gives 0.0 only when the readings give the same numbers. A Finance user who is asked anyway, with different numbers, has no score. #51 should extend the rubric.
- **I8, stale or loose text.** #48 still has the "Blocked until metrics-platform#75 is closed" note, and it is closed. #48's "no list of team names outside tests" can't be literally true once #49's `users.yaml` has one user per team. Epic #1's "Ambiguity" decision doesn't mention teams. #26 doesn't try the team feature in Claude Desktop, and can run before it is built.

## 8. Not checked

- The text of the MCP specification (see section 3).
- I didn't build the lake or run metrics-platform's tests. The numbers come from the fixture files, by hand.
- Whether "revenue" really means these metrics to Finance and Sales: that is Ajay's to confirm, in #50.
- Nothing is built yet, so no rule could be tested in code and no eval run applies.
