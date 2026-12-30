# Session log: plt-028-last-rules-markers

Date: 2026-12-30
Author: partner
Tool and model: claude-code / Claude Opus 5.5
Plan IDs: PLT-028

## Summary
The last code slice of PLT-028, part B: two stop markers that wait for the partner's own yes. Card 2 (Q-927 (5), Eldon's item 54): a running writer that finds its main file replaced stays `fenced` and leaves `.corrupt` with `main_file_replaced`, only while the lock file at the path is its own, so the next start refuses the copy until a person looks. Card 6 (Q-926 (6)): a running file that SQLite finds damaged in a read, a deferred step 7, the WAL truncation, a write or its `COMMIT` leaves `.corrupt` with its reason, behind the same check. Damage or a swap found while a file starts still leaves no marker. Builder sub-agent of the coordinator, on top of parts A1 and A2. Nothing is wired.

## Files touched
- services/gateway/spool/constants.py: `main_file_replaced` joins the reasons that need the lock-file check.
- services/gateway/spool/stops.py: every `.corrupt` marker passes the lock-file check; in a fenced file only the replaced-file marker is retried.
- services/gateway/spool/spool.py: the replaced-file stop writes its marker once the file serves; the damaged stops of a running write, its `COMMIT`, and a read or step 7 that SQLite reports damaged write theirs; `close()` retries the one marker a fenced file may write.
- services/gateway/spool/reads.py: a replaced file found by a read, and damage found by a read or the WAL truncation, stop the same way.
- services/gateway/tests/test_plt_028_audit_spool_last_markers.py: 13 tests.
- services/gateway/tests/: five older test files expect the new marker (slice2b6b2, slice2b6d, slice2b6e, slice2b6g, slice2b6h).
- docs/specs/gateway-audit-spool.md (sections 3 and 7.3), services/gateway/spool/README.md (points 18, 20 and the open points), docs/runbooks/gateway-audit-spool-markers.md, docs/open-questions.md (rows Q-926 and Q-927).

## Checks
- The spool package's tests: 1,044 passed (46 files, 16 workers).
- 15 mutants, one per new guard or call site: each turns a test red.

## Decisions
- None taken here. Rows Q-926 and Q-927 say whose word is on record and that the partner's own yes is open.

## Tokens or cost
Unknown.

## Next step
The partner's own yes on cards 2 and 6, then both founders' reads (PLT-028).
