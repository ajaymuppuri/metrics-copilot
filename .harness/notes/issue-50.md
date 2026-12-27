# Issue #50: Team readings in the glossary and get_context (Phase 1 teams 3/5)

## Ajay

## Round 0: implementer

- "sales" is both a team and another word for "revenue". A `team` node now answers to "<name> team" in the longest-phrase matching, and is left out of the result (ADR-0029). "Sales teams", plural, still gives "revenue".
- Assumed: the team rules touch only a term with team readings, so naming another team never makes "conversion" or "org" ask back.
- Assumed: a user whose team has no reading (product) and who names another team gets `named_teams`, as the issue's "other than the user's" says. Without a user nothing changes.
- The readings' teams are kept on the `can_mean` edges only, not also in the term node's properties.
- Without a user, `get_context` gave the same result for all 20 golden questions before and after.
- Not run: `make eval`, though the server instructions changed (it spends the plan).
- Memory: searched for a team named in a question and for a team's definition in `get_context`; nothing helped.
- [for Ajay] Please confirm on the PR: "revenue" is `net_revenue` for Finance and `gross_billed_revenue` for Sales; growth and product have no reading and are asked.
- [for Ajay] A Finance user's "What were our sales in November?" counts as naming Sales: `ask_back: false`, both readings, no `use`. Claude then chooses.
- [for Ajay] The term's `why` still ends "Ask which one is meant." when the entry says `ask_back: false`. It was left so that results without a user don't change.

## Round 1: reviewer

- 1 must-fix: the entry says `ask_back: false` with `use`, while its `why` says "Ask which one is meant." Dropping `why` there leaves results without a user unchanged (tried in a copy).
- Not checked: whether Claude really asks because of it. That needs an eval run.
- [for Ajay] "What was our revenue growth?" and "revenue by product" count as naming the Growth and Product teams, so a Finance or Sales user is asked which revenue they mean.
- [for Ajay] A Product user's "What were our sales?" is no longer asked back, and no reading is assumed: Claude picks. Before this PR it was asked.
- Proposed rule (repo): when code overrides a choice from the glossary, it also drops or replaces the text that explains that choice.

## Round 2: implementer

- Fixed the round 1 must-fix: an entry whose `ask_back` the team rules turn off has no `why`. This replaces round 0's note about the `why` text. Product keeps it, and results without a user are unchanged.
- Built both design questions, as the coordinator decided; Ajay sees them when he confirms the PR. An ordinary "growth" or "product": the user's own reading comes in `if_ordinary_word`. "Our sales": a team's name that alone gave the term isn't counted. No expected value of the issue changed (ADR-0029). This replaces round 0's note on a Finance user's "our sales".
- [for Ajay] Both differ from the issue's "Another team named" text. The PR body's "Different from the issue" shows them; please confirm.
- Memory: not searched again for a two-line fix from the review.

## Round 3: implementer

- Merged `build/issue-49-profile`, which has main and #79's `uncertified` names. `glossary.ingest` now takes the graph's nodes (#79) and its teams (#50). A team's "<name> team" and the uncertified names take their words in the same matching and don't get in each other's way.
- Added the wordings the review of #79 found missing. Net and gross revenue churn and revenue retention are entries of their own, as they are other metrics. "Average revenue per customer" goes with "per account", not with "per user".
- Without a user, the 20 golden results are the same as on `build/issue-49-profile`.
- Memory: not searched again for a merge and a list of wordings.
- [for Ajay] Please confirm the uncertified names with the teams; the PR body lists them.

## Round 2: reviewer

- Round 1's points are settled and the merge lost nothing. 1 must-fix: "our sales in November compared with sales in October" counts as naming Sales, because the new rule only looks at a word said once. Product and Growth then aren't asked.
- The fix I tried in a copy changes one test, "How do Sales count sales?": Finance then gets its own reading, as ADR-0029 already accepts for "How were Sales in November?".
- Not checked: whether Claude follows `if_ordinary_word`. That needs an eval run.
- [for Ajay] "What was our sales revenue?" from a Product or Growth user isn't asked: it counts as naming Sales, and there is no reading of their own to fall back on.
- Proposed rule (repo): a rule about a word in a question is also tested with that word said twice.

## Round 4: implementer

- Review round 2, must-fix: a team's name that alone gave the term now isn't counted however often it is said (the reviewer's fix).
- Changed on purpose: "How do Sales count sales?" from Finance had `named_teams: ["sales"]` and now gets Finance's own reading. The rule changed, and ADR-0029 already accepts the same for "How were Sales in November?".
- Design question, option B: with an ordinary word in `named_teams` and no `if_ordinary_word`, Claude asks. It is one rule with the `if_ordinary_word` case, in `ASK`, so the instructions and `get_context`'s description can't contradict each other.
- Without a user, the 20 golden results are the same as on `origin/main`.
- Not checked: whether Claude follows the rule. That needs an eval run.
- Memory: not searched again for two review points.

## Round 3: reviewer

- Round 2's points are settled, 0 must-fix. One suggestion: "if a team in `named_teams`" should be "if every team", for a question with two names ("What would Sales report as revenue growth?" from Finance).
- Not checked: whether Claude follows the rule. That needs an eval run.
- [for Ajay] Still yours to confirm: which team means which metric, the uncertified names, and the two cases under "Different from the issue" in the PR body.
- Proposed rule (repo): a rule about a team's name in a question is also tested with two teams' names in it.
