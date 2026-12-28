# Session log: opr-013-hang-tests-runner-speed

Date: 2026-12-27
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: OPR-013, OPR-016, SEC-009

## Summary
Three red tests on `main` (runs 52109076578 and 52108928119) were faults of the tests. They now give the same result on a slow runner, and still go red when the isolation they guard is broken.

## Findings
- **Pilot host (two tests, five cases):** the host's limit of 0.3 s ran on every call, also on those of company B. B's own call (opening its run, with its transactions in the usage file, or a read) took longer than that. With slowed transactions B failed as often when company A was healthy as when it hung, so A was not the cause. In production these calls have 10 s.
- **Shared rate limit (one test):** the test looked before the thread that asks the store had begun. A moment later the store had been tried, once.
- No source file changed.

## Files touched
- `services/operate/tests/agentdefs/test_pilot_host.py`: the short limit runs only on the calls that hang; B's calls may take a minute. The test counts how many calls the host waited for (three, then A has no place left).
- `services/operate/tests/runtime/test_sharedlimit.py`: the test moves the time of the rest itself, waits for the try, and also checks that the other nine callers have returned.

## Checks
- Reproduced with slowed transactions, a late thread scheduler and a late start of the thread that asks the store: the old tests go red, the new ones pass. Processor and disk load alone did not make the old steps fail on a Mac, and the logs of the red runs do not say which call of B ran out of time.
- Faults put in on purpose, each red: places shared by all companies, one lock or two workers for all, one time budget for all, no cap for a company, no time limit; nobody tries the store, everybody tries it, the others wait for the one that tries, an answer does not end the rest.

## Second round, after a read by Claude Sonnet 5.6 at 6cdb3e8c (two Mediums)
- The pilot host tests now prove the configured limit again: they read the limit at the place where the host waits for a call that hangs (0.3 s, three times), instead of only counting the calls. With 30 s in place of the configured limit they are red.
- The rate limit test now fails when a caller does not return after the store has answered.
- The faults above were put in again, and the reader's two: all red. Slowed on purpose: green.

## Decisions
- None.

## Next step
Other tests in `test_sharedlimit.py` still measure real time (`test_a_store_whose_try_fails_rests_again`, `test_a_store_that_hangs_holds_up_a_few_calls_and_not_every_one`).
