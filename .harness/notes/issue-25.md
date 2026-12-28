# Notes on #25

## Round 1: reviewer

- Passed, 0 must-fix. The two pins hold the same rows, metrics and SQL; only texts differ.
- Not checked: how Claude uses the descriptions.
- [for Ajay] `get_context` changed, so an eval run compared with the last recorded one is still due. It uses your plan.
- [for Ajay] The `plan_tier` dimension's text in metrics-platform is less exact than the column's. An issue there would fix it.
- Proposed rule (repo): `make platform-diff` should also report changed table and column descriptions, now that Claude reads them.
