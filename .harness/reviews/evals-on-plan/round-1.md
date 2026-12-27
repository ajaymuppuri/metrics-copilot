# Review: evals on the plan (PR 72), round 1

Reviewed head: `536b5fa67c65ad9218b69001f70062765db00446`

## Verdict

**CHANGES NEEDED, 3 must-fix.** The switch to `claude -p` works and grading reads the same transcript as before. But two ways of being charged are still open, and nothing keeps the account's email out of the files that get committed.

1. **API credits can still be spent.** With an `ant auth login` profile on the machine and no `/login`, the check passes and the evals run on that profile's API organization.
2. **Usage credits can still be spent.** When the plan runs out and usage credits are on, the run goes on and is billed.
3. **The account's email can be committed**, in `results.json` and `report.md`.

The first fix also makes the code smaller: `/login` becomes the only sign-in, and the token path goes.

## Change map

| File | What it does now |
|---|---|
| `packages/evals/claude.py` (new) | The one way to call Claude: checks the sign-in, runs `claude -p` in an empty folder, checks its first event, stops it on a time limit, and turns a usage limit into its own error |
| `packages/evals/agent.py` | Builds the transcript from the event stream instead of running the API's tool loop |
| `packages/evals/extract.py`, `judge.py` | Same prompts, models and retry, through `claude.structured` |
| `packages/evals/run.py` | Checks the sign-in, runs 2 evals at a time, stops at the usage limit; the price table is gone |
| `packages/evals/report.py`, `transcript.py` | Cost is called API-equivalent; a stopped run is marked partial |
| `conftest.py`, `tests/fake_claude.py`, tests | A stand-in for `claude` on the PATH |
| `pyproject.toml`, `uv.lock` | `anthropic` is gone; `mcp` is a dev dependency |
| ADR-0023, ADR-0006, `AGENTS.md`, `README.md`, `evals/README.md`, `docs/plan.md`, `Makefile` | The decision and the new wording |

## Flow

```mermaid
flowchart TD
    A[make eval] --> B{"claude auth status (new)"}
    B -->|not a plan| X[exit with a message]
    B -->|"ant profile: oauth_token (must-fix 1)"| C
    B -->|claude.ai| C["claude -p, empty folder (new)"]
    C --> D{"first event (new)"}
    D -->|"server not connected, extra tool, key"| E[error outcome]
    D -->|ok| F[events to Transcript]
    F -->|time limit or dead server| E
    F -->|usage limit| L["error, no new evals start (new)"]
    F -->|"on usage credits (must-fix 2)"| G
    F --> G[extract, grade, judge]
    G --> R["results.json, report.md: email not removed (must-fix 3)"]
```

## Tests

`make test` passed: `330 passed`, then `19 passed, 0 failed, 1 rule` from the reference check. No test was skipped.

| File | Passed | Failed | Skipped |
|---|---|---|---|
| `tests/test_claude.py` (new) | 28 | 0 | 0 |
| `tests/test_recording.py` (new) | 12 | 0 | 0 |
| `tests/test_run.py` | 55 | 0 | 0 |
| `tests/test_judge.py` | 35 | 0 | 0 |
| `tests/test_extract.py` | 5 | 0 | 0 |
| `tests/test_grade.py` | 59 | 0 | 0 |
| `tests/test_report.py` | 33 | 0 | 0 |
| 6 other files in `tests/` | 79 | 0 | 0 |
| 7 files in `deployments/metrics-platform/tests/` | 24 | 0 | 0 |

## What I ran

Claude Code 2.1.358 with this branch's `claude.run`, against a stand-in for the API on localhost. It had a fake home folder, a fake sign-in with a planted email, and every other host blocked. No real model and no real credentials.

### Sign-ins

| On the machine | `auth status` | What the request was sent with |
|---|---|---|
| `/login` only | `claude.ai`, with an `email` field | the plan's login |
| `ant auth login` profile only | `loggedIn: true`, `authMethod: oauth_token` | **the ant profile's token**, `apiKeySource: none` |
| The same, with `ANTHROPIC_CONFIG_DIR` set to a folder that doesn't exist | not run | nothing sent: `Not logged in · Please run /login` |
| `/login` and an ant profile | `claude.ai` | the plan's login |

### On usage credits

The stand-in sent the headers of a used-up plan with credits allowed. The call succeeded, and the harness carried on:

```text
('success', False, 'hi')
rate [{'status': 'rejected', 'rateLimitType': 'five_hour', 'overageStatus': 'allowed', 'isUsingOverage': True, 'overageInUse': True}]
```

`run_question` on the same event gives `completed`, `usage_limit=False`.

### What the model is sent

The whole request besides the question: "You are a Claude agent, built on Anthropic's Claude Agent SDK.", our system prompt, today's date, and:

```text
# userEmail
The user's email address is planted@example.invalid. ...
```

The planted `~/.claude/CLAUDE.md` was not in it, and there were no tools. Leaving out one setting at a time:

| Setting left out | Effect on the request |
|---|---|
| `CLAUDE_CODE_DISABLE_ARTIFACT` | none |
| `CLAUDE_CODE_DISABLE_AUTO_MEMORY` | none |
| `CLAUDE_CODE_DISABLE_CLAUDE_MDS` | none |
| `CLAUDE_CODE_DISABLE_ENVIRONMENT_INFO` | the folder, system and shell are sent, so it is needed |

### Email in the recorded files

`report.write` on a result whose answer and detail name an address: `results.json` holds it 2 times, `report.md` once. With `Path(email): "<account>"` added to `places`, both hold it 0 times.

## Acceptance criteria

| Criterion | | Evidence |
|---|---|---|
| Every model call goes through one small module; `anthropic` is gone | ✅ | `packages/evals/claude.py`; `uv.lock` |
| On the plan, never on a key | ❌ | A key in the shell is dropped (`tests/test_claude.py::test_no_key_and_no_provider_setting_reaches_claude`), but see "Sign-ins" and "On usage credits" |
| Nothing of the machine reaches the graded run | ✅ | "What the model is sent". The email does, which is accepted if it is removed from what is committed |
| Same transcript for grading | ✅ | `tests/test_recording.py::test_each_step_is_recorded_with_its_text_calls_tokens_and_time`, and `deployments/metrics-platform/tests/test_agent.py` with the real server |
| Server not connected is an error | ✅ | `tests/test_recording.py::test_a_server_that_is_not_connected_is_an_error_not_an_answer_without_tools` |
| Usage limit stops the run and is said | ✅ | `tests/test_recording.py::test_a_usage_limit_is_an_error_that_can_be_told_apart`, `tests/test_run.py`; not when credits take over |
| Time limit is an error | ✅ | `tests/test_recording.py::test_a_call_that_never_ends_is_an_error` |
| Extraction and judge unchanged but for the call | ✅ | The diff; `tests/test_judge.py`, `tests/test_extract.py` |
| Cost is honest | ❌ | "On a plan nothing is charged per question" isn't true on usage credits (must-fix 2) |
| Docs and ADR moved | ✅ | ADR-0023; no text is left that says to use an API key |
| Works on macOS | ✅ | By reading only: no Linux-only call. The sign-in is in the Keychain, found through `HOME` and `USER`, which are kept |

## Findings

### Must-fix

1. **`packages/evals/claude.py:53`: an `ant auth login` profile is taken for a plan.** It reports `oauth_token`, the same as a plan's token, and `apiKeySource` is `none`, so both checks pass and the run is billed to that API organization. The old `AGENTS.md` told people to run `ant auth login`, so such a profile may well be on Ajay's Mac. The docs also say an expired login can fall back to it. Fix, with less code:
   - accept only `claude.ai`, and drop `CLAUDE_CODE_OAUTH_TOKEN` like the other `CLAUDE*` variables. The temporary config folder (lines 167-170), the blanked token in `platform_server`, `PLAN_SIGN_INS` and their tests go;
   - set `ANTHROPIC_CONFIG_DIR` to a folder without profiles, in the environment of both the check and the runs, which closes the fallback;
   - test that `oauth_token` is refused.
2. **`packages/evals/claude.py:200`: a used-up plan with usage credits on is billed.** Claude Code goes on at API rates, `isUsingOverage` is true and the call succeeds, so nothing stops. Raise `UsageLimit` when `isUsingOverage` is true (one line and a test). A call already under way may still be billed, so also say in `evals/README.md` and ADR-0023 that turning usage credits off in claude.ai is what rules it out, and correct "nothing is charged per question" in the report.
3. **`docs/decisions/0023-evals-on-the-plan.md:30`: the account's email can be committed.** The repo is public, and nothing removes the address from `results.json` or `report.md`. See below for the smallest fix.

### The email

Using plain `/login` and removing the email from what is written **is sufficient**. `claude auth status` gives it as `email`, and `report.clean` already goes through every text of the run, the judge's reasons and errors included, before both files are written. So `check_ready` can return the address and `run.main` add it to `places`; I checked that this works as it is. The transcripts and `results.full.json` stay in `data/`, which git ignores, as with this machine's paths. What it doesn't catch is a name the model derives from the address; that isn't worth more code. Correct ADR-0023 line 30 to say this, and test it with an address in the answer.

### Suggestions

- `packages/evals/claude.py:36`: `CLAUDE_CODE_DISABLE_ARTIFACT` and `CLAUDE_CODE_DISABLE_AUTO_MEMORY` changed nothing in the request, and line 31 drops two variables that `SETTINGS` sets anyway. All can go. Keep `CLAUDE_CODE_DISABLE_CLAUDE_MDS` as the one documented guard.
- `packages/evals/agent.py:154`: a reply cut off at the token limit, followed by a failed request (`529`), is recorded as `completed` and graded as a wrong answer; the error is lost. Rare. Keep at least the error text, or make it an `error` when the result failed for another reason than the token limit.

## Not checked

- A real run on a plan, on a Mac: the Keychain, the real models, `--json-schema` with them, and the wording of a real usage limit.
- The real headers when usage credits take over. I built them from the names in the Claude Code program; `isUsingOverage` isn't in its documentation.
- That an expired login falls back to an ant profile: it is in the documentation, but my stand-in kept using the expired login.
