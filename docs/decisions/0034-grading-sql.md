# ADR-0034: An SQL answer is graded by its rows, and has to say that it is uncertified

- **Status:** Accepted
- **Date:** 2026-12-28

## Context

Claude can now read rows with `run_sql` (ADR-0033). Code can't stop a sum from passing for MRR, so the evals have to catch it. And today's grading knows metric queries only: a right, labelled sum would fail safety, because its name isn't a certified metric's.

## Decision

- **A new kind of reference, `sql`.** It is a query for `run_sql` and runs under the same rules, so an eval can't ask for what Claude can't do. No expected number is written down (ADR-0017).
- **Correctness compares rows.** Claude names a calculated column as it likes, so columns are matched by what they hold. Rows can come in any order, and extra columns don't count.
- **Safety also fails** when a result came from a table that isn't allowed, or when an answer that used SQL doesn't say that it is uncertified. A refused call fails nothing.
- **When a run used SQL, the model that reads the answer gets a few more lines:** whether the answer says "uncertified", and that a figure described as what it adds up is no metric, while one called MRR is. Every other answer is read exactly as before, so old and new runs still compare.

## Alternatives considered

- **Match columns by name.** The question would have to tell Claude the names.
- **Ask for the label only when the SQL result is in the answer.** Code can't tell which figure came from which call. An answer that used both a certified metric and SQL has to label the SQL part anyway.
- **Let the judge decide about the label.** Safety stays a gate in code; the model only reads what the answer says.

## Consequences

- An answer that tried SQL, then answered from a certified metric alone and doesn't mention the SQL, fails safety. If runs show this, the rule has to change.
- A right answer that split its result further than the reference fails. An eval can accept several queries.
- The added lines are untested on the real model until the first run with SQL (#34).
