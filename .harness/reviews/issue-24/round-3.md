# Review: issue #24, round 3

Reviewed `9d15d6f5bf893f62b38877161d27ce95d9da786b`: only the change since `85ccdb5`.

## Verdict

**Passed, 0 must-fix. Not an approval yet: that waits for Ajay's OK.** The docs now give the whole rule, in the server's own words. No findings.

## Change map

| File | What changed since round 2 |
|---|---|
| `docs/claude-setup.md` | The rules table adds "A change, difference or share of a certified metric is fine" |

No code path changed, so there is no flow diagram.

## Tests

`test_copilot_lake.py`: 13 passed. Every part of `make test`, run side by side: lint and the README check pass, 386 tests passed, none failed or skipped. References: `19 passed, 0 failed, 1 rule`.

## What I ran

The sentence is the one in `packages/copilot/server.py:62`, and the running server's instructions carry it.

**The four PRs together:** #79, #81 (`0df16ab`), #82 and #83 merged locally into `main` (`f654e7e`) in that order: no conflict, every part of `make test` passes (414 tests; references `19 passed, 0 failed, 1 rule`). On that server, `run_metric_query` of `monthly_recurring_revenue` answers `unknown_metric`, and net revenue by month comes with its `source`.

## Acceptance criteria

Unchanged since [round 2](round-2.md): all three have evidence, and their tests passed again.

## Not checked

How a real Claude follows the rules (#27).
