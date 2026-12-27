# Session log: plt-028-slice-2b8-fix2

Date: 2026-12-27
Author: partner
Tool and model: claude-code / Claude Opus 5.5, high effort (author of the code); committed by the coordinator (Claude Opus 5.6)
Plan IDs: PLT-028

## Summary
Fix round 2 of slice 2b-8 (#1112): the answer to the read of c54b306c by Eldon's side (Claude Sonnet 5.6; 1 Medium, 6 Low).
- M1 is closed: the late file is looked at again after every late COMMIT, before anything counts as written.
- L2 and L5 are fixed here.
- L1 was already closed in slice 2b-9.
- The M1 change narrows L3.
- L4, and the guards of L6 that this change does not touch, are left for a follow-up slice.

## Files touched
- `services/gateway/spool/late.py`:
  - **One look for both places.** `_late_changed` checks the folder's device and inode, the late lock, the late file and its `-wal`. It runs before each TX10, as before, and again after its COMMIT (M1).
  - **The look after the COMMIT fails.** Nothing is settled, and the rows stay in memory as maybe written. The late file is refused for the rest of the run with the words "may or may not be at the path", as after a COMMIT whose result is not known. The page also counts the rows reported written earlier in the run.
  - **The look cannot be made.** The page `late_rows_unconfirmed` goes out once, and the next try looks again.
  - **An earlier unconfirmed COMMIT stays unconfirmed** until a whole `write_late` passes.
  - **The `-wal` is pinned earlier.** This now happens inside the first transaction, before the first row, not after the COMMIT.
  - **The folder sync (L2)** is done again on each try until it passes.
- `services/gateway/spool/reads.py`: `late_rows()` no longer takes the writer lock (L5, spec 5.4 "Reads off the lock").
- `docs/runbooks/gateway-audit-spool-markers.md`: a row for the new page `late_rows_unconfirmed`.
- Tests: the new file `test_plt_028_audit_spool_slice2b8_fix2.py` has 14 tests. The workflow runs `unittest discover`, so it needs no workflow edit.

## Checks
- **Against c54b306c:** all 14 new tests are red.
- **Breaks:** 9 one-line breaks in one scratch copy, each red by a named test.
- **Full set:** all `test_plt_028_audit_spool*` files and `test_edge_gateway` give 667 tests OK. They pass again with `time.monotonic` and `time.monotonic_ns` set to 200 s after boot.
- **Joined onto 2b-9 (bf8fa2c5) and slice 3 (421f7c5a)** with `git merge-file`:
  - No textual clash in `late.py`, `reads.py` or the runbook; the runbook also merges cleanly with the slice 4 working copy.
  - Late tests on the joined copies: 92 OK and 152 OK.
  - All spool tests on the joined copies pass, except one test that reads `contracts/`, which the scratch copy does not hold.
- **The other guards of L6, removed in the joined slice 3 copy:**
  - The second look in the stopped-file read: red by slice 3's tests.
  - The `-journal`/`-shm` check and the damaged-file refusal: no test turns red, so they are still open.
  - Closing the late file at shutdown: a test waits for ever instead of failing.
- **Repo checks:** check_docs 0 errors (1 old warning), scan_secrets 0 hits, check_repo_hygiene OK, check_no_engine_imports OK. compileall OK.
- **Advisor:** two calls. The second found that a later batch could clear an earlier unconfirmed COMMIT; this is fixed, with a test that is red without the fix.

## Next step
The fix-check by Eldon's side reads only this change. After that, the coordinator joins it into 2b-9 and slice 3.
