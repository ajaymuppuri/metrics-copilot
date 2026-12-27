# ADR-0024: Agents share past sessions through a local funes memory

- **Status:** Proposed
- **Date:** 2026-12-27

## Context

What an agent learns in one issue rarely reaches the next. The notes and reviews in `.harness/` hold only what an agent chose to write down, and other agents see them only after the merge. Searching git history for it is slow.

Ajay wants the text-to-SQL work in metrics-copilot and metrics-platform to try [funes](https://github.com/huggingface/funes), which keeps agent sessions word for word and searches them by meaning and by keyword. It has to work with other agents than Claude, and stay local.

## Decision

- Both repos opt in to the agents' memory of [agents-harness](https://github.com/ajaymuppuri/agents-harness#the-agents-memory) with a `.harness/memory` file. Its hook saves the sessions of these repos only, to `~/.harness-memory`. Nothing is published.
- The harness searches it when it plans an epic and before it builds an issue, and gives the hits to the implementer. Reviewers don't search it.
- A hit is evidence. Rules stay in `AGENTS.md`, tests and decision records.
- Each implementer notes what it searched for and whether that helped, so that Ajay can judge the trial.

## Alternatives considered

- **`funes add claude`, funes's own setup.** Less to maintain, but it saves every project on the computer and imports its whole history.
- **Notes in git only.** Every agent sees them, cloud ones too, but they miss what nobody wrote down. They stay.
- **A shared memory on Hugging Face.** Would reach cloud agents, but publishes whole sessions to a private dataset. Not while the trial is local.
- **A knowledge graph.** A service to run and keep in sync, for questions nobody has asked yet.

## Consequences

- Cloud sessions neither save to the memory nor see it. The trial covers only work done in Claude Code on Ajay's computer.
- The memory starts empty: there is no earlier session of these repos on that computer.
- It can hold secrets, and dropped ideas look like current ones.
- Any agent with a shell can search it, but only Claude Code sessions are saved.
