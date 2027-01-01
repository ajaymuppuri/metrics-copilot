# ADR-0047: Tests run in parallel, have a time limit, and can run without a lake

- **Status:** Accepted by Ajay on 2027-01-01
- **Date:** 2027-01-01

## Context

`make test` took about 5 minutes, and Ajay asked why, and how new tests can stay quick. Timing each of the 1,123 tests of commit 58571a6 on 4 cores showed:

- 28 tests took 192 of the 266 seconds. The 929 tests that need no lake took 40.
- One file took 75: it compared every metric through the copilot's server, and asked that server for the numbers to compare with too. A query takes about 1 second there and 0.2 on the platform, because the server first reads the data checks, the gaps and the latest days.
- All tests ran one after another, and the check of the references another 28 seconds after them.
- Seven tests repeated what others cover.

## Decision

- **The test files run in parallel,** with pytest-xdist and `--dist loadfile`, as in metrics-platform. The tests of a file stay in one process, so that they share a server or a graph.
- **`make test-fast` runs all that needs no lake.** `make test` stays the check before a commit and in CI.
- **A time limit, in `conftest.py`:** in CI a test fails after 10 seconds in `tests/` and 45 in a deployment's tests, with its setup. On other computers the run only names it: with twice as many processes as cores, 8 tests went over the limits tried at first and nothing else failed. `@pytest.mark.slow(seconds=, why=)` gives one its own.
- **The numbers to compare with come from the platform directly.** The copilot's server compares four metrics, which cover each kind. The sums of all 15 metrics that can be compared are checked without the server, in three queries.
- **The references are checked in four processes.**
- **CI runs `make test-fast` if a pull request changes only Markdown.** The job is still named `test`, which `main` requires. No lake test reads this repo's Markdown.
- **The repeated tests are gone.** One was the full dry run of `make eval SERVER=platform`. What is left of it: `test_agent.py` gives the platform's server to the stand-in for Claude, and `test_run.py` runs the option with stand-ins.

## Alternatives considered

- **A smaller lake for the tests.** The time goes into starting servers and into their checks, not into reading rows, and the evals need the full data.
- **Run only the tests a change can affect.** It can miss a failure, and `make test-fast` already answers in seconds.
- **Spread single tests over the processes** (`--dist worksteal`). Slower: each process then makes the same server or graph again.
- **Compare all metrics through the server, in parallel.** With 18 at a time the server's own time limits held numbers back, and with 2 or 4 it was no faster.
- **Limits of 5 and 20 seconds.** The first choice, but on 4 busy cores one test of each folder went just over (5.1 and 20.1), and CI's speed varies: one run took 1.6 times as long as the next. A limit that fails now and then is worse than a higher one.

## Consequences

- The time limit counts real seconds, so a slow CI machine can fail a test that is fine elsewhere.
- Tests of different files may not share files or ports, or depend on order.
- The server still repeats its checks for each query. Keeping their results until the lake changes would make answers faster too; that is a change of its own, as those checks hold back wrong numbers.
