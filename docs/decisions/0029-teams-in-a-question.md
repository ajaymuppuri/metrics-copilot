# ADR-0029: How a team's name in a question is read

- **Status:** Accepted
- **Date:** 2026-12-27

## Context

[ADR-0015](0015-team-aware-definitions.md) has the asker's team settle an ambiguous term, and [#50](https://github.com/ajaymuppuri/metrics-copilot/issues/50) leaves the choice to Claude when the question names another team. A team's name is matched as a whole word, and "sales" is also another word for "revenue".

## Decision

- **"<team> team" names the team, not a term.** The phrase takes its words as any longer phrase does, so "How did the sales team do on refunds?" doesn't give the term "revenue". It is no match of its own. This holds with or without a user.
- **The team still counts as named.** "How did the sales team do on revenue?" from a Finance user has `named_teams: ["sales"]`.
- **A team's name that alone gave the term doesn't count as named,** however often it is said. In "What were our sales?" "sales" is the word for revenue: Finance and Sales get their own reading, and a team without one is asked. With another word for the term, as in "What would Sales report as revenue?", Sales is named.
- **With another team named, the user's own reading comes along in `if_ordinary_word`** (its `use` and `assumption`), when their team has one. "Growth" and "product" are ordinary words too ("revenue growth", "revenue by product"), and only Claude can tell: the server's rule on asking, in its instructions and in `get_context`'s description, says to use that reading then, instead of asking. A user whose team has no reading gets no `if_ordinary_word`, and the rule says to ask them, also when `ask_back` is false ("our sales revenue" from Product). `named_teams` and `ask_back` stay as they are.
- **Teams change only a term with team readings.** "conversion" and "org" have none, so a user's team or a named team leaves their `ask_back: false` as it is.

## Alternatives considered

- **Drop "sales" from the other words for "revenue".** "What were our sales?" would no longer lead to the term.
- **A list of phrases that are no term, in the glossary.** A second list to keep in step with the teams.
- **Count a named team without a reading only as "<team> team".** "Revenue growth" would give Finance its reading, but "What would Product call revenue?" would no longer be asked back, against [#50](https://github.com/ajaymuppuri/metrics-copilot/issues/50).
- **Count every team's name, also one that alone gave the term.** A Finance user's "our sales" would get no reading, and a Product user's no question back, so Claude would pick between two amounts.
- **Ask back for any term when the named team has no reading.** It would ask about readings that give the same numbers, against [ADR-0003](0003-ambiguity-and-citation.md).

## Consequences

- "Sales teams", in the plural, still gives the term "revenue".
- A question about another team that says only "sales" ("How were Sales in November?", "How do Sales count sales?") is read as the asker's own.
- Whether a team's name is an ordinary word rests on Claude and the instructions, not on the server.
