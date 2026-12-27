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

## Round 1: implementer

- Merged `build/issue-50-team-readings` (#84, with `main`) without conflicts.
- Must-fix and the three suggestions taken. The judge's rule is now one for every eval that expects no question; its message for evals without a user is unchanged. A behaviour eval with a `user` is refused.
- From #84's round 3: `ASK` says "every team in `named_teams`", not "a team".
- `get_context` on the five questions, each as its user, still gives the expected reading. 473 tests passed, none skipped; references 24 passed, 0 failed, 1 rule.
- [for Ajay] The judge's prompt changed again, so `make judge-check` still has to run before the next recorded eval run. It uses your plan.
- Memory: searched for a `user` on behaviour evals and the judge's ask-back rule for a team; nothing helped.

## Round 2: reviewer

- Passed, 0 must-fix. The merges lost nothing of #84, and every sentence of the five `why` texts matches metrics-platform's definitions.
- Not checked: Claude and the real judge on the five evals.
- [for Ajay] The five evals are ready for you to read. All are `draft`.
- [for Ajay] `ASK` and the judge's prompt changed, so before the next recorded eval run, `make judge-check` should run, then `make eval` and the comparison. Both use your plan.
