# Review: issue #49, round 2

Reviewed `c7877c4ffff72150bc75099630eb7b1c8b120e5a`: only the change since `beca803`.

## Verdict

**Passed, 0 must-fix. Not an approval yet: that waits for Ajay's OK.** A misspelt team now leads to the right file. No findings.

## Change map

| File | What changed since round 1 |
|---|---|
| `packages/copilot/profile.py` | The unknown-team message says to correct the file, or to run `make graph` if the graph is old |
| `docs/claude-setup.md` | The troubleshooting row says the same |
| `tests/test_profile.py` | Checks the new words |

Only the text of an existing error changed, so there is no flow diagram.

## Tests

`tests/test_profile.py`: 10 passed. Every part of `make test`, run side by side: lint and the README check pass, 405 tests passed, none failed or skipped. References: `19 passed, 0 failed, 1 rule`.

## What I ran

The real server, with a copy of the deployment whose `users.yaml` has a misspelt team:

```text
Not a team: finanse (zoe), in <copy>/users.yaml. Correct the file, or run `make graph` if the graph
is old, then restart this server, or unset COPILOT_USER.
exit 1
```

**The four PRs together:** #79, #81 (`0df16ab`), #82 and #83 merged locally into `main` (`f654e7e`) in that order: no conflict, every part of `make test` passes (414 tests; references `19 passed, 0 failed, 1 rule`). The server also starts and answers there with a user from `users.yaml`.

## Acceptance criteria

Unchanged since [round 1](round-1.md): each has evidence, and their tests passed again.

## Not checked

As in round 1: that Claude Code puts the entry's empty `COPILOT_USER` over the shell's.
