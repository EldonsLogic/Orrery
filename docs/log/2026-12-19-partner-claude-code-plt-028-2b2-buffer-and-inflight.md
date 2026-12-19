# Session log: plt-028-2b2-buffer-and-inflight

Date: 2026-12-19
Author: partner
Tool and model: claude-code, Claude Opus 5.5 (builder sub-agent)
Plan IDs: PLT-028

## Summary
PLT-028 slice 2b-2, part 1: the gateway audit spool buffers ordinary records in memory and writes them in batches, and limits each tenant to 8 write-through requests in flight. Stacked on #852. The package is still not wired into the gateway.

## What was built
- `ledger.py`: the in-memory usage mirror, the buffer, the requests in flight and the refusal counters, all under one buffer mutex (5.2 step 1); and a first-come, first-served writer lock (5.4).
- `buffer.py`: path R (`buffer_record`), TX9 (`flush_batch`), the flusher thread (every 200 ms or at 256 records, retry 0.1 s to 5 s), the flush of at most 30 s in `close()`, and `begin_read` / `end_read` for the cap.
- `admission.py`: the 5.1 row R; W and T now count the buffered records in `ord`, which changes what #852 built because 5.1 asks for it.
- README conditions 5 (all but the aggregate loop) and 6.

## Choices to review
- W, T, G, K and S still read the `usage` table inside their transaction. Path R reads the mirror. A test compares the two after every transaction, commit and rollback.
- TX9 applies the 5.3 guard with the 64 MiB floor of path R. 7.2 says TX9 keeps its batch under the guard, but 5.3 names no floor for it.
- A read (TX3) frees its place when it fails too, because no outcome will follow. 5.4 says only "until the outcome commits".
- A buffered record whose `audit_id` is already in the file is dropped, paged and counted in `audit_drop_count`. Keeping it would block every later record.
- A malformed or oversized `idempotency_key` becomes the placeholder that TX12 already uses (#825 M2), so a requester cannot keep their own denial out of the audit. Any other oversized record is counted, then raised.
- The retry delay doubles; the spec gives only 0.1 s and 5 s.

## Tests
- `python3 -m unittest discover -s services/gateway/tests -p 'test_plt_028_*'`: 167 passed (138 before, 29 new).
- The final new suite ran 10 more times, 3 at once: all passed.
- Mutation check in scratch copies: 72 single changes on the final code, 71 caught. An earlier run showed a weak test (the wake-up at 256 records), now fixed. The one survivor is equivalent: `preauth` cannot reach a tenant share, because its file limit is lower.
- One existing test opened hundreds of intents for one tenant. It now uses one tenant per 8, because the cap refuses the ninth; its assertions are unchanged.

## Limits and not built
- The 60 s aggregate loop: left for part 2, because this slice passed the size agreed for it. Refusal counts stay in memory.
- TX10: buffered records of a failed `tenant` file stay in memory and are paged, then lost with the process.
- The sign-in window (4.6) and the in-memory retry of a failed TX2 (4.2). README condition 11 now names both.
- Not checked: commit rates, a really full volume, the production volume type.

## Advisor
Before the approach: the first call timed out, the second answered. Before done: it found that an oversized `idempotency_key` made a record vanish without a count; fixed, with tests.

## Files touched
- `services/gateway/spool/`: `buffer.py` (new), `ledger.py` (new), `admission.py`, `constants.py`, `rows.py`, `spool.py`, `writes.py`, `__init__.py`, `README.md`
- `services/gateway/tests/`: `test_plt_028_audit_spool_slice2b2.py` (new), `test_plt_028_audit_spool_slice2a.py`
- this log

## Decisions
- None. ADR-0069 is still Proposed; the plan row is the permission.

## Tokens or cost
Unknown.

## Next step
PLT-028: RULES 42 security review by a different model, then part 2 (the aggregate loop; path S buckets and the check before the lock; `writes_ready`; the `preauth` floor; the guard-refusal signal).
