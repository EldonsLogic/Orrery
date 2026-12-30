# Session log: sec-009-busy-store-test

Date: 2026-12-29
Author: eldon
Tool and model: claude-code / opus-5.6
Plan IDs: SEC-009

## Summary
The red `Tests` run of `main` at d6385672 (job 162051952387) showed a real defect in the shared rate limiter: the queue of one busy tenant could make the store rest for every tenant. Fixed, with tests that no longer depend on the speed of the machine.

## What was wrong
- Finding no slot (`busy`) counted as a failure of the store for every waiting call. Two calls of one tenant without an answer and the queue behind them made a row of three at once, and the store was left alone for a second for all tenants. `chat-rate-limits.md` point 3 says a busy tenant cannot bring this about.
- What a customer would have noticed: while another company's calls got no answer in time, their own calls were counted with one server's share. Someone over that share but within the real limit was told to slow down. No data crossed between tenants, and no limit was loosened beyond the known share rule. The shared count is off by default.
- Measured with 40 busy threads of tenant A whose store calls take 1.5 times the wait, and a store that answers tenant B at once: 16 of 18 calls of B were not sent to the store before, 0 of 20 after. When the store answers everybody in time (30 % and 80 % of the wait), no call was held back before or after.
- Reproduced without luck: the old test fails on the old code when the last three of its 40 threads start 0.2 s late, and passes on the new code (3 of 3).

## Files touched
- `services/operate/runtime/sharedlimit.py`: finding no slot starts no row of failures, and goes on with one only for a call that began after the last failure.
- `docs/security/chat-rate-limits.md`: point 3 says so, and what one tenant can still cause.
- `services/operate/tests/runtime/test_sharedlimit.py`: the busy tenant test runs on events, not on time; a new test for calls that fail while others are answered; healthy stores get five seconds to answer (0.25 s before), and the rest that ends in `test_a_store_whose_try_fails_rests_again` passes when the test says so.
- `services/operate/tests/runtime/conftest.py`, `test_schedule_host_side.py`, `test_schedule_run_end.py`: the `ctrl_c` fixture is shared. The test of #1098 failed when the shell had switched SIGINT off for a background run; nothing in it depends on load.

## Tests
- Guards taken out one at a time (four mutants): each turns a test red.
- Every store call 0.3 s slower: 24 of 142 tests of `test_sharedlimit.py` failed before, all 143 pass now.
- SIGINT ignored, as in a background shell: 1 of 48 failed before, 48 pass now.
- `services/operate/tests`: 7525 passed, 135 skipped (no PostgreSQL, no Valkey here).
- The three changed test files 30 times beside six busy processes: 30 of 30 green (191 tests each, load average about 25).

## Decisions
- None. The design of ADR-0156 and `chat-rate-limits.md` stays.

## Open
- One tenant can still make the store rest when its own calls time out three times in a row and nobody else gets an answer meanwhile. That is the design (`REST_AFTER`); a row for each tenant would make every tenant wait again in a real outage.
- `counter_store_contract.py` is unchanged: its timed steps leave 0.9 s and more for a slow machine, and it says so.

## Next step
Tier 3 review by a different model.
