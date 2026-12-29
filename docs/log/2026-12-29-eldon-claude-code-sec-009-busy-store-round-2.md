# Session log: sec-009-busy-store-round-2

Date: 2026-12-29
Author: eldon
Tool and model: claude-code / opus-5.6
Plan IDs: SEC-009

## Summary
Fix round for PR #1163 after two reads (ours at a4724ba8, Sam's side in review 6537925551). The first fix closed only part of the defect: a queued call that got a freed slot with no time left still counted as a failure of the store, and a store whose slots were all held was never left alone.

## The rule now (`sharedlimit.py`, `_no_answer` and `_leave_alone`)
- A call without a usable answer is a failure when nobody got one since it began. It adds to the row only when it began after the failure before it had ended. Calls side by side are one failure, and it makes no difference why a call failed.
- When all failures of a row are of one tenant, that tenant rests and the first call of another tenant tries the store at once. Without an answer for that one, the store rests for all.
- One state for the server: the row, the time of the last failure or usable answer, and the one tenant (digest) the row belongs to.

## Findings
- M1 (both reads): closed. Tests `test_a_burst_of_one_tenant_is_one_failure_...` (store gives up at the wait; store holds the slots 1.5 times as long).
- M2: closed. Tests `test_a_store_that_holds_the_slots_of_a_tenant_...` and `test_a_store_that_holds_every_slot_...`.
- M3: closed. The guards named there have new forms, and each turns a test red when it is changed.
- L1: the text is corrected. One tenant alone can no longer take the try from the others. With two or more tenants failing it stays possible, and point 3 says so.
- L2: grew, and point 3 says so. A store that hangs is left alone after 0.75 s, 0.25 s on `main`.
- L3: the text says "whichever tenants they are of".

## Files touched
- `services/operate/runtime/sharedlimit.py`: the rule above.
- `services/operate/tests/runtime/test_sharedlimit.py`: ten new test cases on a clock that only the test moves (`ByHand`); they replace the busy tenant test of the first round.
- `docs/security/chat-rate-limits.md`: point 3 of section 7.

## Tests
- The ten new test cases on older code: 8 red on `main`, 9 red on a4724ba8. Green on both is the one for answers that all come too late: it pins a guard that no test covered. `main` also handles the store that holds every slot.
- `test_sharedlimit.py`: 152 passed, 22 of 22 runs beside six busy processes. `services/operate/tests/runtime`: 1365 passed, 1 skipped.
- 16 mutants of the changed lines and the time guard beside them: all red.
- Fake store, tenant A without answers, 18 kinds of burst, 5 runs each: tenant B is asked in all of them. `main` 2 of 18 kinds.
- Tenant A with 40 threads, B asks for 7 s, six settings: 0 calls of B kept from the store. `main` up to all of them.
- Random store states, 1,800 runs for each version, 2 to 4 servers: the most admitted in one window is the same as on `main` (15, 15, 20 and 30 on limits of 10, 10, 12 and 20).
- A store that hangs, a call every 10 ms: 59 callers of one tenant waited (`main` 20), 53 of six tenants (`main` 21). The longest wait is 0.27 s in all.

## Decisions
- None. ADR-0156 is unchanged.

## Not checked
- Real Valkey and PostgreSQL: CI only.

## Next step
SEC-009: second read of PR #1163 by a different model.
