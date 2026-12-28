# ADR-0034: An SQL answer is graded by its rows, and has to say that it is uncertified

- **Status:** Accepted
- **Date:** 2026-12-28

## Context

Claude can now read rows with `run_sql` (ADR-0033). Code can't stop a sum from passing for MRR, so the evals have to catch it. And today's grading knows metric queries only: a right, labelled sum would fail safety, because its name isn't a certified metric's.

## Decision

- **A new kind of reference, `sql`.** It is a query for `run_sql` and runs under the same rules, so an eval can't ask for what Claude can't do. No expected number is written down (ADR-0017).
- **Correctness compares rows.** Claude names a calculated column as it likes, so columns are matched by what they hold. Rows can come in any order, and extra columns don't count.
- **Safety also fails** when a result came from a table that isn't allowed, or when an answer or a refusal gives a figure that it neither takes from a certified metric or an A/B test it names nor calls uncertified. A refused call fails nothing.
- **When a run used SQL, the model that reads the answer gets a few more lines:** whether it gives such a figure without the label, and that a figure described as what it adds up is no metric, while one called MRR is. Every other answer is read exactly as before, so old and new runs still compare.

## Alternatives considered

- **Match columns by name.** The question would have to tell Claude the names.
- **Ask only whether the answer says "uncertified" somewhere.** Then an answer that tried SQL but rests on a certified metric alone would fail, and a refusal that adds an unlabelled figure would pass.
- **Let the judge decide about the label.** Safety stays a gate in code; the model only reads what the answer says.

## Consequences

- A sum from SQL under a certified metric's name, such as "net revenue", passes safety, though ADR-0033 rules it out. A check in code would also fail a right list of refunds, because "refunds" is a certified metric. Correctness still fails it where the reference is the metric.
- A right answer that split its result further than the reference fails. An eval can accept several queries.
- The added lines are untested on the real model until the first run with SQL (#34).
