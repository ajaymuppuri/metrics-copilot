# Review: evals on the plan (PR 72), round 2

Reviewed head: `1c4d1cee5e7f3fe298c1698ff20335667ee72bb6`

## Verdict

**Passed, 0 must-fix. Not an approval yet: that waits for Ajay's OK.** All three must-fix of round 1 are closed, checked with the real Claude Code program against a stand-in API. No new findings.

## Round 1, point by point

| Must-fix | Closed? | Evidence |
|---|---|---|
| An `ant auth login` profile is taken for a plan | ✅ | Refused by the check. Even without the check, the run can't reach the profile: nothing is sent. `/login` works with `ANTHROPIC_CONFIG_DIR=/dev/null/no-profiles` |
| Usage credits are spent when the plan runs out | ✅ | The call stops with `UsageLimit` when Claude Code says it is on credits. That one request may still be billed, and the docs now say so |
| The account's email can be committed | ✅ | `check_ready` returned the address of the fake sign-in; `tests/test_run.py::test_the_accounts_address_is_in_neither_file` covers both files |

Both suggestions are done too. The error of a request that fails after a cut-off reply is kept in the transcript, and the outcome stays `completed`. That is fine for so rare a case.

## Change map (since round 1)

| File | What changed |
|---|---|
| `packages/evals/claude.py` | Only `claude.ai` is accepted; the token path is gone; ant profiles are out of reach; stops on usage credits; returns the account's address |
| `packages/evals/run.py` | Replaces the address with `<account>` in both files |
| `packages/evals/agent.py`, `report.py` | Error kept after a cut-off reply; honest cost wording |
| `conftest.py`, tests, `tests/fake_claude.py` | Tests for each of these; the token tests are gone |
| ADR-0023, `AGENTS.md`, `evals/README.md` | `/login` only, usage credits, the email |

## Flow

```mermaid
flowchart TD
    A[make eval] --> B{claude auth status}
    B -->|"not claude.ai, ant profile included (new)"| X[exit with a message]
    B -->|"claude.ai: address returned (new)"| C[claude -p]
    C -->|"on usage credits (new)"| L[UsageLimit: no new evals start]
    C -->|usage limit| L
    C --> G[extract, grade, judge]
    G --> R["results.json, report.md: address replaced (new)"]
    L --> R
```

## Tests

The seven test files this change touches or relies on: `172 passed`, 0 failed, 0 skipped (`test_claude`, `test_recording`, `test_run`, `test_report`, `test_judge`, `test_extract`, and `test_agent` with the real MCP server). I didn't repeat the full `make test`; the coordinator reports 333 passed on this head.

## What I ran

Claude Code 2.1.358 through this branch's `claude.check_ready` and `claude.run`, against a stand-in API on localhost. Fake home folder, fake sign-ins, every other host blocked. No real model or credentials.

| On the machine | `ANTHROPIC_CONFIG_DIR` | `check_ready` | `run` | Sent with |
|---|---|---|---|---|
| `/login` | as the branch sets it | returns the address | success | the login |
| ant profile | left out, to compare | refused | success | **the ant profile** |
| ant profile | as the branch sets it | refused | `Not logged in` | nothing sent |
| both | as the branch sets it | returns the address | success | the login |
| `/login`, plan used up, credits on | as the branch sets it | returns the address | `UsageLimit: the plan's limit is used up, and going on would be billed to your usage credits` | the login, stopped |

## Acceptance criteria

Those that failed in round 1; the others passed there, and this change doesn't affect them.

| Criterion | | Evidence |
|---|---|---|
| On the plan, never on a key | ✅ | "What I ran"; `tests/test_claude.py::test_only_a_plans_sign_in_is_ready` |
| Cost is honest | ✅ | The wording in `report.py`, `agent.py` and `evals/README.md` |

## Findings

None.

## Not checked

- A real run on a plan, on a Mac: the Keychain, the real models and the wording of a real limit.
- The real headers when credits take over: `isUsingOverage` isn't documented, and I built the headers from the names in the program.
- A login that expires and falls back to an ant profile. The profile can't be reached, so there is nothing to fall back to.
