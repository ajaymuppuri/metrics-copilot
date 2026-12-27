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
