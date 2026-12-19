# Session log: plt-028-2b4-recovery-step-5

Date: 2026-12-19
Author: partner
Tool and model: claude-code, Claude Opus 5.5 (builder sub-agent)
Plan IDs: PLT-028

## Summary
PLT-028 slice 2b-4: at start the gateway audit spool compares its file with the audit store (recovery step 5), and a rolled-back, replaced or wrong file stops write-through requests. Tested against a fake store. Stacked on #870. The package is still not wired into the gateway.

## What was built
- `store.py` (new): the port with `checkpoint`, step 5 at start (one attempt of 2 s, before step 6 appends), the deferred step 5 in its own thread (every 5 s), the alert after 60 s and the page after 300 s.
- The local read, the 4.7 comparison, the stop reason and its marker are one step under the writer lock.
- `SpoolFile.start(store=...)`, `waiting_store`, `store_compared`, `stream_guard` (6.1).
- README condition 1; condition 7 now says who sets `store_mismatch`.

## Choices to review
- Any answer that is not a sound checkpoint of this instance and stream is a mismatch, not "unreachable". Only an error or no answer is unreachable.
- A file created in this run is a mismatch if the store has any checkpoint for it, also one at 0 (section 1, F9). 4.7 alone would pass that one.
- An answer later than 2 s at start is dropped; the deferred step asks again. The deferred call has no time limit of its own, because the spec gives none.
- After a pass `waiting_store` stays true: in 4.4 only step 7 ends it, and step 7 is not built.
- Without a `store` the file serves as with a store that never answers.
- A local read error in step 5 at start is a local-volume failure, as in step 4. In the deferred step it is retried, except a corrupt file.

## Limits and not built
- Step 7 and reconcile, TX5, TX10, TX11, the retry of TX2, the sign-in window. State events to the platform stream (6.8).
- If the process stops after it creates a file and before step 5, the next start does not know the file was fresh.
- Eldon's I2 on #864 (a duplicate-id refusal is raised, not counted): left as it is. 5.2 step 3 counts refusals over a limit, and the spec asks for no count here.

## Tests
- All seven `test_plt_028_*` suites: 231 passed, 18 of them new. The new suite ran 5 more times: all passed.
- 49 deliberate single breaks: 48 caught at first; one survived, its test was strengthened and it is now caught.
- Not checked: a real store, the production volume type, CI.

## Advisor
Two calls. Before the approach: followed, except that `waiting_store` stays true after a pass (4.4 step 7) and the stop is set inside the comparison's own locked step. Before done: no blocking code finding; its text points are in.

## Files touched
- `services/gateway/spool/`: `store.py` (new), `spool.py`, `stops.py`, `compare.py`, `constants.py`, `buffer.py`, `__init__.py`, `README.md`
- `services/gateway/tests/test_plt_028_audit_spool_slice2b4.py` (new)
- this log

## Decisions
- None. ADR-0069 is still Proposed; the plan row is the permission.

## Tokens or cost
Unknown.

## Next step
PLT-028: RULES 42 security review by a different model, then part 4: step 7 and reconcile, TX5, TX10, TX11.
