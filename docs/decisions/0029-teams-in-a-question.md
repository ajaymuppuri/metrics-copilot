# ADR-0029: How a team's name in a question is read

- **Status:** Accepted
- **Date:** 2026-12-27

## Context

[ADR-0015](0015-team-aware-definitions.md) has the asker's team settle an ambiguous term, and [#50](https://github.com/ajaymuppuri/metrics-copilot/issues/50) leaves the choice to Claude when the question names another team. A team's name is matched as a whole word, and "sales" is also another word for "revenue".

## Decision

- **"<team> team" names the team, not a term.** The phrase takes its words as any longer phrase does, so "How did the sales team do on refunds?" doesn't give the term "revenue". It is no match of its own. This holds with or without a user.
- **The team still counts as named.** "How did the sales team do on revenue?" from a Finance user has `named_teams: ["sales"]`.
- **Teams change only a term with team readings.** "conversion" and "org" have none, so a user's team or a named team leaves their `ask_back: false` as it is.

## Alternatives considered

- **Drop "sales" from the other words for "revenue".** "What were our sales?" would no longer lead to the term.
- **A list of phrases that are no term, in the glossary.** A second list to keep in step with the teams.
- **Ask back for any term when the named team has no reading.** It would ask about readings that give the same numbers, against [ADR-0003](0003-ambiguity-and-citation.md).

## Consequences

- "Sales teams", in the plural, still gives the term "revenue".
- A Finance user's "What were our sales?" counts as naming Sales: no reading is picked for them, and no question back is asked for.
