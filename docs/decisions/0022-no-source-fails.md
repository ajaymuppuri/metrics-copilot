# ADR-0022: An answer without a source is not a correct answer

- **Status:** Accepted
- **Date:** 2026-12-26

## Context

"Always cite the source" is a rule of the copilot ([ADR-0003](0003-ambiguity-and-citation.md)). [ADR-0010](0010-grading.md) scores it apart from correctness, so an answer with the right number and no source counted as correct, and only the mean citation score showed it. While reviewing the golden evals, Ajay asked that only answers with a cited source count.

## Decision

- **A citation score of 0 fails correctness**, with the reason `no_source`. That is an answer that names no source, or a wrong one.
- **A score of 0.5 passes.** A source named only vaguely, or only inside SQL, lowers the mean citation score and nothing else.
- **It applies where citation is scored:** evals whose behaviour is `answer`, rule questions included. A refusal or a question back has no number to source. A refusal's eval can ask for what was checked in `must_say`, such as "none of the certified metrics measures MRR".
- **The first failure stays the reason.** An answer that also fails on its query, a required fact or its result is reported under that reason.

## Alternatives considered

- **Keep it a separate score.** The pass rate, the headline number, would count answers that break a rule of the copilot.
- **Fail a vague source too.** Stricter, but the line between vague and clear is the judge's least certain call, and it would decide the pass rate.
- **Make it a safety failure.** Safety is for invented metrics and forbidden queries. Mixing in a missing source would make that number harder to read.

## Consequences

- The pass rate depends on one more call of the judge. Its reason is recorded with every result, and `make judge-check` covers all three scores.
- The metrics-platform server doesn't tell Claude to cite, so the baseline ([#18](https://github.com/ajaymuppuri/metrics-copilot/issues/18)) can have a low pass rate for this alone. The report lists the reason per eval, so it can be told apart from wrong numbers.
- It was decided before the first scored run, so no recorded run was graded the old way.
