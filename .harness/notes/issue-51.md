# Issue #51: Evals that ask the same question as two teams

## Ajay

## Round 0: implementer

- The issue's numbers are from an old test lake, so the five drafts hold reference queries and `differ`, no numbers (ADR-0017). `must_say` is on the three answers that have to name a team's definition.
- `user` is checked with `copilot.profile.users()`, so `profile.py` stays the one reader of users.yaml.
- Assumed: `SERVER=platform` lists the skipped evals in `results.json` (`skipped`, empty in older runs) and at the top of the report. A run with nothing left to ask stops.
- The judge gets the eval's `user`. Test counts in `test_judge.py` changed only because there is a thirteenth case.
- Not run: `make judge-check` and `make eval` (they spend the plan).
- [for Ajay] For "What would Sales report as revenue ...", `get_context` gives a Finance user both readings and `if_ordinary_word` with `net_revenue`. The eval expects `gross_billed_revenue`; whether Claude gets there needs an eval run.
- Memory: searched for an eval's `user` with one server per user and for telling the judge the asker's team; nothing helped.

## Round 1: reviewer

- 1 must-fix: two `why` texts count a lost chargeback on "the day of each". It counts on the card payment's date, and 1 November holds one that was lost on 27 December.
- Net (69,196.65) and gross (71,030.79) differ on today's lake for 1 to 3 November.
- Not checked: the real judge and Claude on the five evals.
- [for Ajay] The judge's prompt changed, so `make judge-check` should run before the next recorded eval run. It uses your plan.
- [for Ajay] CI hasn't run on this PR: it conflicts with `main` until #84 is updated and this branch takes that in.
- Proposed rule (repo): a `why` that involves chargebacks says they count on the card payment's date.
