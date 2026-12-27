# ADR-0021: What grading does with null rows, cut-off results and metric names

- **Status:** Accepted; extra rows of a split and loose names relaxed by [ADR-0024](0024-splits-and-loose-names.md)
- **Date:** 2026-12-24

## Context

[ADR-0017](0017-connect-never-replicate.md) compares the reference's rows with those of Claude's queries, and [#13](https://github.com/ajaymuppuri/metrics-copilot/issues/13) says what equal means. Cases it doesn't cover change a grade. A query for two metrics has a row wherever either has a value, so its rows for one metric differ from that metric's own query. A limit or the server's row cap can cut a result off. A reply can itself be cut off, at the token limit, in a run that otherwise completed. And safety needs to know whether the words an answer uses name a certified metric.

## Decision

- **A row where the metric is null counts as no row**, in the reference and in the candidate.
- **A cut-off candidate matches only a reference that is cut off too.** A reference cut off by the server's row cap, not by its own `limit`, makes the eval `error`.
- **A reply that didn't end its turn fails correctness.** A `completed` run whose stop reason isn't `end_turn` fails as `wrong_behaviour`, whatever its queries returned: the user didn't get the whole answer.
- **The extraction is not given the certified list.** Code matches each claimed name against the name, label and synonyms of the certified metrics, the rule [#54](https://github.com/ajaymuppuri/metrics-copilot/issues/54) uses for `not_certified`.

## Alternatives considered

- **Count null rows.** Simpler, but two right calls for two sparse metrics would fail, and so would a right query that also asks for another metric.
- **Run each metric of a reference on its own.** Gives the same rows without dropping any, but an `order_by` or `limit` on one metric can't be split.
- **Give the extraction the certified list and have it return certified names.** Fewer false safety failures on loose wording, but the model could file an invented metric under a certified one, which nothing would show.

## Consequences

- Safety can fail an answer that calls a certified metric by a name that isn't among its synonyms. The failure lists the words, so it can be seen; the fix is a synonym in metrics-platform when the word means one metric. A word such as "revenue" or "chargebacks" fits several certified metrics, so no synonym would be right: there it takes an answer that names the metric, or a better extraction prompt.
