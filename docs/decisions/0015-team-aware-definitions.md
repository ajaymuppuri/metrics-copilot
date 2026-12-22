# ADR-0015: The asker's team picks which definition an ambiguous term means

- **Status:** Accepted (not built yet; issues [#48](https://github.com/ajaymuppuri/metrics-copilot/issues/48) to [#52](https://github.com/ajaymuppuri/metrics-copilot/issues/52)). `context/` moved to `deployments/metrics-platform/` by [ADR-0016](0016-deployment-folder-and-eval-sync.md)
- **Date:** 2026-12-22

## Context

Two teams can define the same word differently: "revenue" is `net_revenue` to Finance and `gross_billed_revenue` to Sales. [ADR-0003](0003-ambiguity-and-citation.md) makes the copilot ask back every time, because the numbers differ. Someone in Finance would get that question whenever they say "revenue", though their team already answers it.

To use the team, the server has to know who is asking. This version has no sign-in, so Ajay asked for dummy teams, with metrics-platform's metric owners using the same list.

## Decision

- **One certified metric per definition.** Each has its own name and owner. The copilot never blends two definitions or makes up a third ([ADR-0004](0004-never-invent-metrics.md)).
- **metrics-platform holds the only list of teams** (`finance`, `growth`, `product`, `sales`), as dbt `groups`; its Python code reads the same file. This repo reads them from the dbt manifest into the graph and keeps no copy ([metrics-platform#75](https://github.com/ajaymuppuri/metrics-platform/issues/75), its ADR-0010).
- **The glossary says which team means what.** A reading of a term can list the teams that use it, stored on the graph's `can_mean` edge. This is separate from the metric's owner, the team that maintains the definition.
- **Identity is runtime context, not graph content.** The graph is the same for everyone. The server resolves user, then team, and passes the team into `get_context`. The team is never a tool parameter, so neither Claude nor the question's text can set it.
- **A stub stands in for sign-in.** `context/users.yaml` maps dummy users to teams, and `COPILOT_USER` picks the user when the server starts. Both sit behind one function, so sign-in through OAuth, with teams from the identity provider's groups, can replace them later.
- **How a term resolves:**

| Case | Answer |
|---|---|
| The question names a metric ("net revenue") | That metric, whatever the team |
| The user's team has a reading of the term | That reading, saying so: "Using Finance's definition of revenue, net_revenue, because you're in Finance" |
| No known team, or the team has no reading | As in ADR-0003: ask back if the numbers differ |
| The user asks for another team's definition | That team's reading, naming the team |

- **Evals ask the same question as two users.** "What was our revenue?" must give Finance 4,633.89 and Sales 5,202.99 on the eval lake, and ask back for Product, which has no reading.
- **It belongs to Phase 1**, after the glossary, `get_context` and the source rules, and before the Phase 1 eval rerun ([#27](https://github.com/ajaymuppuri/metrics-copilot/issues/27)). It extends the glossary and `get_context` while they are new. Without a user the server behaves as before, so the comparison with the baseline stays fair.

This refines ADR-0003 rather than replacing it: a known team makes one reading the likely one, and the assumption is still stated.

## Alternatives considered

- **Always ask back.** Needs no identity, but repeats a question the user's team already answers.
- **One default definition for everyone.** Simple, but quietly wrong for every team that doesn't use it.
- **Let the user or Claude state the team, as a tool parameter.** No config needed, but a team can then be guessed or made up, and it couldn't later carry access rules.
- **One graph per team.** Copies almost everything to change a few edges.
- **A new phase, or Phase 3.** Keeps Phase 1 smaller, but the glossary and `get_context` would be reopened soon after they were built, and their evals run twice.
- **A copy of the team list here.** The two lists would drift apart.

## Consequences

- The Phase 1 team issues need a pinned metrics-platform commit that has metrics-platform#75 (merged 2026-12-22, `047ce09`). Phase 1 grows from 9 issues to 14, and two of the new ones need Ajay (#50, #52).
- **The stub is not security.** Anyone can set `COPILOT_USER`, so it may choose a definition but must never guard data. Access rules (which team may see which metrics or rows) can use the same profile, but only after real sign-in, and need their own ADR.
- Real sign-in also means serving over HTTP: MCP's OAuth flow is for HTTP servers, not the local stdio server planned here.
- This repo is public, so `context/users.yaml` holds only made-up users.
