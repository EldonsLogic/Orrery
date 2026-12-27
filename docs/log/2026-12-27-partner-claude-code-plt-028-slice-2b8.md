# Session log: plt-028-slice-2b8

Date: 2026-12-27
Author: partner
Tool and model: claude-code / Claude Opus 5.5 (author of the code); committed by the coordinator (Claude Opus 5.6)
Plan IDs: PLT-028

## Summary
Slice 2b-8 of the gateway audit spool: TX10, writing the late file (spec 4.1, 4.2, 6.6, 7.1 DP10, 7.4 item 4). Once the `tenant` file stops after actions ran, each held write outcome and each buffered record goes to `spool-late.db` once, outside the chain. Nothing is wired; the start check of the late file and its recovery are slice 3.

## Files touched
- `services/gateway/spool/late.py` (new): TX10. Outcomes first (arrival order), then the buffer; `seq` null; identity and route fields from the intent kept in memory at TX1, never from the stopped file; the late-row MAC under the committed active key; at most 256 rows per transaction and 1,280 per failure. Only `failed_closed` and `corrupt` while the tenant lock file at its path is this writer's; never `fenced`. The late file is this run's own: its own `.lock`, created exclusively (0600) with no side file before it, inode pinned and compared, `-wal` compared. Before writing, a held outcome is looked for in a `failed_closed` file still at its path (fresh read-only connection): found, it is not written again. A `corrupt` file gets `.corrupt` before its first late row. A failure pages once and is retried every 5 s; an I/O error on its COMMIT, damage, or a file not ours stops TX10 for the run.
- `outcomes.py`: TX10 after a failure once the file has stopped; an outcome committed into a file that then left the path stays held for the late file (Low 2 of the read of #1108). `spool.py`: the intent's fields kept at TX1, the active key (also `writes.py` TX7); the commit settles also when an interrupt lands right after COMMIT returned (L6); `close()` runs TX10 and pages as lost only what is left, also for a graceful stop with records left (4.1). `buffer.py`: the flusher retries TX10. `reads.py`: `late_rows` counts this run's rows. `schema.py`, `crypto.py`, `constants.py`: DDL, MAC, numbers.
- README condition 11 and runbook row `buffered_records_held`: the lines that became untrue. The spec: none became untrue.
- Tests: new `test_plt_028_audit_spool_slice2b8.py` (30 tests; GLB-T86 first half, GLB-T66 DP10, GLB-T85 late part). Changed assertions that encoded "TX10 not built": slice2b2 (2 tests), slice2b6d (1 test plus the BEGIN allow-list), slice2b6d_fix1 (1), slice2b7 (1).

## Checks
31 one-line breaks, each red by a named test of the new file. All 22 `test_plt_028_audit_spool*` files and `test_edge_gateway`: 640 tests OK. compileall OK; check_docs 0 errors (1 old warning); scan_secrets 0 hits; check_repo_hygiene OK. Two advisor calls; the second found four gaps (no look in the stopped file after the stop, the late connection checkpointing on close, a corrupt file read as failed closed at the next start, `late_rows` after an unresolved COMMIT), all fixed with red tests.

## Questions (recommended answer in the PR text)
1. Corrupt and fenced files (4.2 names only `failed_closed`). 2. The graceful stop with records left retires the instance (4.1 against 4.4 step 2). 3. An I/O error on the late COMMIT (4.2 retry against section 3 F7). 4. A held outcome whose own COMMIT was unresolved is written late with the same result. 5. Order across outcomes and records. 6. `late_rows` counts in memory (Q-927 (1)).

## Read of #1108 (four Lows, coordinator 327)
Taken here: Low 2 (an outcome committed into a file that left the path stays for the late file) and the L6 point (a record whose COMMIT took is never written twice; tested). Left for slice 2b-9 (size): Low 1 (the stop overrun; open Low L5 is larger than stated: 48 kept outcomes of 4.9 s each made `close()` take 235 s, not about 10 s more), Low 3 (the test that reads in flight take no write place, and the options for a share per company), Low 4 (the backoff test and the `record_outcome` None-without-page probe).

## Next step
Review of this slice (Eldon's line-by-line, RULES 42); then slice 3: the start check of the late file and its recovery.

## Fix round 1 (read of 57992faf by Claude Sonnet 5.5: 1 Medium, 5 Low; builder Claude Opus 5.5)
M1: a held outcome is never dropped for another row in the stopped file; it is written late too (spec 4.2 F4, 7.4 step 2, residual F9: the store flags two results), and the look takes the read pragmas and the `-wal` check before writes. L1, L4: README condition 11. L2: `close()` says "not confirmed written" after an unresolved late COMMIT. L3: a link, folder, unreadable file at the late lock, or a file where the folder was, is refused, not retried.
L5: tests for B1, B2, B7, B11, B12, B15, B16, B17, B18, B23; each red with its one-line break in a scratch copy (23 breaks). 43 tests in the slice file.
