# ADR-0046: Look into missing rows without being asked, and learn new checks from follow-up questions

- **Status:** Accepted
- **Date:** 2027-01-01

## Context

Ajay asked for the net revenue of 2026. The answer warned that Acme Europe's one-off purchases of 28 to 30 September are probably missing ([ADR-0043](0043-missing-days-and-changed-counts.md)). He then had to ask three more times to learn how far the gap goes: did other rows arrive on these days, is it only this business unit, is it one country, did clicks drop at the same time?

He wants a feedback loop: what he looks into by hand once, the copilot does by itself from then on.

## Decision

**1. The warning `days_missing` comes with what these questions would have found.** The first checks are his:

| Check | Says |
|---|---|
| `of: part` | Which other kinds of rows of the same business unit came every day, on some days or not at all |
| `of: rows` | The same for the missing kind of row in the other business units |
| `of: both` | Which countries otherwise have such rows, so whether it is only one |
| `kind` | Whether another kind of row that comes daily, such as clicks, also fell |

- **A check is one line of data,** under `look_into` in `source.yaml`: a column and which rows to split by it, or another kind of row. So a new one, such as by plan, needs no code.
- **Code runs them, not Claude.** They come with every such warning, in the same call, and cost no extra step.
- **They compare with the 7 days before and after.** What never comes around then isn't mentioned. For another kind, "usual" is the median day around: the message says if none came, if the gap's days average less than half of it, or if they have somewhat fewer.
- **They give no counts, and are called uncertified.** The message names the table they were read from. A count would stand beside a certified number and could be taken for one.
- **A check that fails is named, and nothing else is lost.** A test runs each check on the lake, so that a typo shows before a merge.
- **They don't say why the rows are missing.** Only the load's logs can, and the message says so.

**2. New checks come from the follow-up questions.** `make follow-ups` lists what was asked on the web page after such a warning, with the SQL that answered it. An agent proposes the checks that are missing, and Ajay approves them, as with the evals ([ADR-0009](0009-eval-authoring.md)). `follow_ups_read_to` in `source.yaml` says up to when the questions were dealt with. The steps are in [AGENTS.md](../../AGENTS.md#when-rows-are-missing-learn-from-the-follow-up-questions).

## Alternatives considered

- **Tell Claude in its instructions to ask these questions.** It would take more steps and tokens each time, and may be skipped.
- **Turn each follow-up question into a check at once.** One odd question would then be in every later answer, and nobody would have looked at it.
- **Keep the questions themselves as a list for Claude to work through.** Any question could be learned, but each costs a query by Claude, and its figures are uncertified.
- **Let Claude sort the follow-up questions on a schedule.** It would use the plan without a question, and there are few of them.

## Consequences

- Every query for a metric with a gap somewhere takes about a quarter of a second longer, also for another period: gaps are read before the period is looked at.
- Answers about such a period get a sentence or two longer, also when nobody would have asked.
- "Didn't come" can be chance for what is rare, such as a small country. The check names it all the same.
- A question that is neither a split by one column nor about another daily kind of row needs code.
- Only questions on the web page are found. Claude Desktop and `make chat` keep theirs elsewhere.
- No eval was run with the longer warning yet: that uses Ajay's plan and needs his yes.
