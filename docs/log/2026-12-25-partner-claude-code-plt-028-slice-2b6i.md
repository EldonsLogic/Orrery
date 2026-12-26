# Session log: plt-028-slice-2b6i

Date: 2026-12-25
Author: partner
Tool and model: claude-code / Claude Opus 5.5 (author of the code); committed by the coordinator (Claude Opus 5.6)
Plan IDs: PLT-028

## Summary
Slice 2b-6i of the gateway audit spool, on top of #1063: during a start of an old file, an error that only says SQLite could not read now ends the start with no marker in every step (4 to 7, the usage rewrite, TX6, the read of the source key, TX0 before its COMMIT), so the next start checks the file again. Damage, a failed row check and COMMIT errors keep what they did.

## The answers (quoted from the brief)
The partner, in chat, 2026-12-25 09:41Z: "13: A, 1: A, 3 to 7: A, 11: A, 14: A, 8 to 10 ok". (a) `SQLITE_IOERR_CORRUPTFS`: the log checks itself again, nobody unlocks it by hand: the partner yes, Eldon's side recommends it. (b) Step 5, TX6 and the source key: the same rule: the partner yes, Eldon's side yes (his general word, 2026-12-25). (c) A full disk on COMMIT leaves no marker: the choice in #1063 stands: the partner yes, Eldon's side yes.

## Files touched
- `services/gateway/spool/spool.py`: `_interrupt_if_passing` (only while `starting`; step 5 of a file this start created keeps `.failed`, F9) and `_passing_cause` replace the step filter and `_raise_if_full`; TX6 and the source key use them; TX0 pages `start_interrupted` for a passing error before its COMMIT and no longer lets a failed ROLLBACK escape; `MemoryError` on COMMIT is rolled back and `at_commit`; one in the open or TX0 pages.
- `services/gateway/spool/errors.py`: `IOERR_CORRUPTFS` out of `_NOT_PASSING`, with the reason and the cost.
- README (line 27), spec 7.4 (line 280), runbook (rows, hard-link Lows of #1063's last check, Known gaps): the answers with name and date.
- Tests: new `test_plt_028_audit_spool_slice2b6i.py` (13 tests, one sweeps 101 statements x 3 codes); `test_edge_gateway.py` `blob` masks the audit id (#1098 flake).

## Tests changed on purpose
- 2b3 `test_an_error_reading_the_source_key_never_escapes_start`: old: IOERR wrote `.failed`; new: `StartInterrupted`, no marker, on a fresh and an old file.
- 2b4 `test_local_error_during_step_5_is_a_local_volume_failure`: old: IOERR in step 5 `.failed`; new: `StartInterrupted`, no marker; a code-less error still `.failed`.
- 2b6h `PASSING` gains `SQLITE_IOERR_CORRUPTFS`; `test_damage_keeps_what_it_did` no longer lists it.

## Checks
Each change shown red by switching it off (10 mutations; the state gate by a direct call). All 21 `test_plt_028_*` files, `test_edge_gateway`, `test_qa_023` OK. check_docs 0 errors (1 old warning), scan_secrets 0 hits, check_repo_hygiene OK, compileall OK.

## Next step
Eldon's line-by-line (ADR-0031) and the RULES 42 review of this slice; then the rest of PLT-028 (late file TX10, the 7.4 exit).

## Fix round 1 (review of f46d7651, RULES 42 FAIL on M1; builder Claude Opus 5.5)
- M1: `_rollback` also catches `MemoryError`, so a ROLLBACK that did not take keeps `.failed` (`tx6_commit_unresolved`, `usage_rewrite_rollback_failed`). On a serving file the same now fails closed (`<tx>_rollback_failed`, `<tx>_commit_unresolved`) instead of a raw `MemoryError` with the transaction open; at TX0 it pages `corrupt` `tx0:<code>`.
- L1: tests for TX0's ROLLBACK (`corrupt` `tx0:SQLITE_BUSY`). L3: a full disk in step 5 of an old file named in README and spec (7.4, 7.2), with tests; spec 4.4 row 6 no longer says "a full disk only". L2, L4: runbook words.
- L5: new `DeeperSweepTests` (FULL and `MemoryError` at every statement; five codes at every first fetch, every statement of a fresh file and of a wrong store answer); the sweeps run on tmpfs.
- Open for the partner, unchanged: step 5 of a file the start created keeps `.failed`.

## #1063 exception closed: step 5 of a new file (builder Claude Opus 5.5, coordinator 302)
- The partner's answer, typed in chat 2026-12-26 14:11:33Z, word for word: "A for all as recommended" (card: a brand-new server whose very first start hits a brief problem, such as a full disk, must not keep its new security log shut; A = fix it). Covers only new, empty logs.
- `store.py` `_compare`: a file this start created with any store answer stops as `store_mismatch` by the answer alone, its marker written before the first statement of step 5 (after the look at the main file, so a swapped file keeps today's result) and paged even if the read then fails (also in the deferred step 5).
- `spool.py` `_interrupt_if_passing`: step 5 of a new file pages `start_interrupted`, no `.failed`, for the same passing errors as an old file and also for `BUSY`, `MemoryError` and the other passing codes on its COMMIT (that transaction writes nothing), but only once `_fresh_kept` holds: no store checkpoint, or the stop marker is written. A stop marker that could not be written keeps `.failed`; an I/O error on COMMIT keeps it; old files unchanged.
- Tests (2b6i file, 27 now): seven new, two changed (`test_a_fresh_file`, the old `keeps_the_marker` test replaced); each of nine mutations turns at least one red.
- Not covered: a full disk before the new file's first COMMIT still leaves the cut-off first start that every later start refuses; the second start of a still-empty log is an old file, so BUSY on its step 5 COMMIT keeps `.failed`; a kill or a restart between the create and the stop marker lets the next start pass a 0/0 store checkpoint, so records of a removed log that were never forwarded go unnoticed (older than this change, not widened by it). Spec 4.4 row 6, 7.2, 7.4, README item 18 and the runbook (rows `<step>:<code>`, `start_interrupted`, Known gaps) say so.
