# Notes: issue #17

## Ajay

## Round 1: reviewer

- [for Ajay] Eval 12 (US dollars): the new line also asks for the reason, which could fail a good answer, and stops being true once the SQL fallback can read original amounts. Suggested: `no certified US dollar figure is available`.
- Not checked: the real judge on the four new `must_say` lines. Look at them in the first real run (#18).

## Round 2: reviewer

- Eval 12's line is fixed as agreed. When the SQL fallback arrives (Phase 2), read `no US dollar figure is available` again: the fallback can read original US dollar amounts.
