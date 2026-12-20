# Session log: plt-028-2b3-buckets-and-readiness

Date: 2026-12-19
Author: partner
Tool and model: claude-code, Claude Opus 5.5 (builder sub-agent)
Plan IDs: PLT-028

## Summary
PLT-028 slice 2b-3: the gateway audit spool limits security refusals before they reach the writer lock, always sends a refusal with its own code, writes its refusal counts every 60 s, and can stop write-through requests with markers that survive a restart. Stacked on #864. The package is still not wired into the gateway.

## What was built
- `security.py`: the per-source and per-file buckets, the check of `R_s` before the writer lock, the keyed source digest, and `record_security_refusal`, the contract of the TX12 caller (section 3).
- `aggregates.py`: the 60 s aggregate loop (5.2 step 5), on the flusher thread, and once more in `close()` after the last flush; what cannot be written pages `refusal_counts_lost`. Each refusal is counted once and written once.
- `stops.py`: `ready`, `writes_ready`, the 4.8 reasons and their marker files, retried every 5 s.
- The `preauth` volume floor counts the open rows of the `tenant` file (5.3), and a guard refusal pages when it starts and when it ends.
- README conditions 3, 4, 5 (aggregate loop), 7, 8 and 10. Texts corrected after the #852 review: condition 12 and `__init__.py`.

## Choices to review
- A security refusal whose `method` (or other route text) is too large is recorded with the `-malformed-` placeholder of #825 M2 in that field. Nothing is cut short. This is the point "Outside this diff" of the #864 review.
- The unit of `R_s` is taken on the in-memory mirror before the lock and given back if the write fails. The bucket token is not given back.
- The source digest uses `K_mac` with its own tag. The spec names no key, so this is provisional (Q-634).
- An unknown stop marker stops write-through too.

## Tests
- All six `test_plt_028_*` suites: 201 passed, 34 of them new.
- The final new suite ran 10 more times at once: all passed.
- Mutation check in scratch copies: 87 single changes, all caught (7 of them by hitting the time limit). An earlier run left three survivors; the tests were strengthened for them.
- `test_plt_028_audit_spool.py`: the base `setUp` replaces the bucket clock, so the older suites do not meet a bucket. No assertion changed there. Two assertions in older suites changed: they now also expect the aggregate row that `close()` writes.

## Limits and not built
- The in-memory retry of a failed TX2 (4.2): left for the next part, because of the size agreed for this one.
- The sign-in window (4.6): it needs the store state of later parts.
- Who sets a stop reason (recovery steps 5 and 7, PLT-032) and the exit of `intents_missing`.
- A refusal that arrives after the last aggregate of `close()` is not recorded, so the listener must finish its requests first (README condition 5).
- Not checked: commit rates, a really full volume, the production volume type.

## Advisor
Before the approach: answered and followed (the reserve is taken on the mirror before the lock; integer time). Before done: it found that an unchecked `tenant_id` became a counter key and could stop the platform aggregate for good. Reproduced with a failing test, then fixed: such a refusal is counted under the platform.

## Fix round 1 (review of #870 at 54b3d5ac by Claude Sonnet 5.5; same builder model)
- M1: the 60 s aggregate step runs also when TX9 raises. An unexpected error in it pages `aggregates_failing`.
- M2: `ready` stays true under `key_missing`; only `writes_ready` clears. README condition 7 says what must still be served.
- L3: key rotation asks for the serving state, not `ready`.
- L4: the digest and the count are under the `finally` of `send`; a digest that cannot be made counts under the source `unknown`.
- L5: `write_aggregates` runs one call at a time, under its own lock.
- L6: README condition 10 says that only `volume_floor` warns early.
- L7: an error in the source-key read at start fails the file closed, or makes it corrupt, as step 4 does.
- L8: start refuses an `instance_id` over 64 encoded bytes. The number is provisional; the spec gives none.
- Both Info points: `__init__.py` lists conditions 13 to 15, and condition 4 asks the listener to bound the request size.
- Each new test for M1, M2, L3, L4, L5, L7 and L8 was first run on the old code and failed there, except the size check of the fullest aggregate, which only confirms the bound.
- Tests: the six `test_plt_028_*` suites, 213 passed (204 before, 9 new). 18 single changes to the new code: all caught; the first run left one survivor, and its test was strengthened.
- The fullest platform aggregate in that size check (64-byte instance, key and tenant ids, every reason at 10^9) is 4,074 of 4,096 bytes, so larger counts could still pass the limit.
- `test_plt_028_audit_spool_slice2b2.py`: the two start helpers take the guard's first reading only for a serving file, because a file with a missing key is now `ready`.
- Advisor: two calls in this round, before the approach and before done; both followed.

## Files touched
- `services/gateway/spool/`: `security.py`, `aggregates.py`, `stops.py` (new), `admission.py`, `buffer.py`, `constants.py`, `errors.py`, `ledger.py`, `spool.py`, `writes.py`, `__init__.py`, `README.md`
- `services/gateway/tests/`: `test_plt_028_audit_spool_slice2b3.py` (new), `test_plt_028_audit_spool.py`, `test_plt_028_audit_spool_slice2b.py`, `test_plt_028_audit_spool_slice2b2.py`
- this log

## Decisions
- None. ADR-0069 is still Proposed; the plan row is the permission.

## Tokens or cost
Unknown.

## Next step
PLT-028: RULES 42 security review by a different model, then the in-memory retry of TX2, and recovery steps 5 and 7.

## Line-by-line changes (2026-12-19, coordinator 206, Claude Opus 5.5, advisor Opus 5.5)
Eldon's line-by-line review at 0c9e2f10 asked for four changes, all made: item 10 (`RECORD_UNITS` instead of `1` in `buffer.py`), item 19 (README condition 6: the scan of `in_flight` under the mutex), item 28 (`start` refuses a `tenant_file` unless it is the `tenant` file and `preauth` is starting), item 49 (a test for item 28).
