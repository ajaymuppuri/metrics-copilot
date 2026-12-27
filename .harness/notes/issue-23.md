# Issue #23: get_context tool (Phase 1 5/9)

## Ajay

## Round 0: implementer

- What Claude gets of a decision record: only the lines that mention the matched metric (ADR-0027).
- Time dimensions are not matched, so the result never shows `revenue__event_date`: a query takes `metric_time`.
- "A metric's table" is reached through its inputs and measures, as `net_revenue` has no measure of its own.
- Rank: metric name, synonym and term come before a label, an `also` word and a dimension's short name ("plan tier"). `truncated` is left out when false, and is true when matches are cut to 5 too.
- `get_context` is answered by the copilot itself, so it works while the platform's server is down.
- A question that names a dimension but no metric ("churn by region") gets the dimension, the list of certified metrics and the message.
- [for Ajay] Not tried with a real model, in Claude Desktop or on macOS. No eval run (#27); `make eval` needs `make graph` first, or `get_context` answers with an error.

## Round 1: reviewer

- Two must-fix, both found by running the golden questions through the tool: a false "nothing certified covers this" on 5 of 20, and `ask_back: true` on "net revenue ... across sales regions".
- The first [for Ajay] line of round 0 is out of date: a question that names only a dimension does get the metric list and the message now.
- [for Ajay] "sales" is another word for revenue in the glossary and also a team, so "How did the sales team do on refunds?" still gives the revenue entry with `ask_back: true`. #50 (teams) should settle that.
- "chargebacks" alone, "bill" and "text test" are not synonyms of any metric. Adding them is a change to metrics-platform.
- Proposed rule (repo): a change to `get_context` or the glossary is tried on every golden question, looking at what each one matches.

## Round 1: fixes

- The no-match message now sends Claude to the certified metrics first, and only then to "not covered".
- A term is left out when the question also names one of its readings.
- All 20 golden questions tried: only "What was our revenue" asks back.

## Round 2: reviewer

- All four findings of round 1 are fixed. No new ones.
- CI failed on `dbde855` in the timing test of `tests/test_recording.py`, which this PR doesn't touch. `main` has the fix (`be3f268`).

## After round 2

- Ajay asked on #78 what happens to a word nobody listed. "Income" matched nothing, so Claude would have picked a revenue metric without asking. The no-match answer now lists the glossary's terms too, and says to ask again with the one that fits.

## Round 3: reviewer

- The new no-match answer changes nothing else: the 20 golden questions and 26 others give the same matches as before. It costs about 33 tokens more.
- [for Ajay] An unlisted word next to a listed one still goes unnoticed: "income and refunds" gives refunds only, without the terms.
- [for Ajay] "MRR" matches nothing, but "monthly recurring revenue" written out matches the term revenue and asks back net or gross, without saying that MRR isn't certified. This was so before round 3. A draft trap eval with the words written out would show in #27 whether Claude still refuses.

## Round 4: implementer

- The no-match message now says to call again with the same question, using the term in place of the word: calling with the term alone asked back net or gross although the user had said net. Checked on a built graph: "net income" gives no match and the terms, "net revenue" gives `net_revenue` with nothing to ask.
- Memory: searched "does Claude ask back when the question says net revenue"; nothing helped.

## Round 5: implementer

- "Monthly recurring revenue" matched the term revenue and asked back net or gross, never saying MRR isn't certified. The glossary now names uncertified metrics; such a name takes its words and comes back in `not_certified`.
- A question that names only an uncertified metric gets no `terms` and not the no-match message, which would send Claude looking for another word for it. The certified metrics stay listed.
- Of the 20 golden questions only `mrr-november` changes, and no certified name, label or synonym does.
- [for Ajay] Check the list at the end of `glossary.yaml`: MRR, ARR, ARPU, revenue churn, recurring revenue, net revenue retention (NRR) and gross revenue retention (GRR).
- Memory: the round 4 search covers this; no new search.

## Round 6: implementer

- Added "recurring revenue", "net revenue retention" (NRR) and "gross revenue retention" (GRR): the first asked back net or gross, the other two matched `net_revenue` and `gross_billed_revenue`. "Recurring revenue" is its own entry, because as a wording of MRR the answer would name a monthly figure the question didn't.
- Memory: the round 4 search covers this; no new search.

## Round 4: reviewer

- Passed, 0 must-fix. Of the golden questions only the MRR one changes, and no certified name, label, synonym or glossary word does.
- Listing "revenue churn" doesn't catch "net revenue churn": "net revenue" has as many words and wins. Each such name needs its own entry.
- #79, #81, #82 and #83 merge into `main` in that order without a conflict, and all tests pass together.
- [for Ajay] When you check the list in `glossary.yaml`: net and gross revenue churn, average revenue per customer or account, and revenue retention are not on it. The first two give a certified metric, the others ask net or gross.
