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

## Push of 2026-12-31: the stack says what Eldon answered (PR #1191)
- Eldon's answer D, by button, 2026-12-30 ("All four strict (Recommended)", PR #950 comment 8235330844): a main file or `-wal` whose time went back by more than 1 microsecond at the same size now stops the writer as written over in place (`main_file_rewritten`, `wal_rewritten`, `.corrupt`; `fenced` without one if `owner.epoch` then reads higher), at every look that compares (before `BEGIN`, under the lock after it, before the checkpoints of the truncation and of `close()`); `file_time_set_back` then pages which file went back and by how much. A move inside the 1 microsecond allowance still only pages, at most once a minute (P). services/gateway/spool/spool.py, constants.py.
- Tests: services/gateway/tests/test_plt_028_audit_spool_last_checks.py: three tests that pinned "paged, not stopped" changed to the new rule, one more for a single file back, and five older-copy tests (main file, `-wal`, under the lock after `BEGIN`, at `close()`, a higher epoch). Six of them fail on the code before this push because it does not stop; two more fail there only on their page words (moves inside the allowance, and the higher epoch, which was already `fenced`).
- Texts: spec sections 1 (points A and B), 3, M6 and 11 (Q-629, Q-631), spool README conditions 12, 14, 15 and 20 (a) and new conditions 22 (Q-629) and 23 (Q-631), the runbook row `file_time_set_back` and its known gaps, rows Q-629, Q-631, Q-914, Q-915, Q-917 and Q-927 with Eldon's answers and the partner's open word.
- docs/PLAN.md: PLT-028 back to `doing` (Q-629 and Q-631 are answered by Eldon and not built; which row takes them is asked). The line in docs/log/2026-12-30-partner-claude-code-plt-028-stack-join.md that says the row is done no longer holds.
- Checks: every PLT-028 test file, the plan, questions and hygiene checks (counts in the PR text).
- Push after Eldon's side's review 6567899329 and comment 8238246499 (#1191): a count the store refuses (below 16 MiB, the band, the 8-row cap) now pages `aggregates_failing` once a round, also kept in memory as before (aggregates.py; four tests in test_plt_028_audit_spool_last_checks.py, three red without the new line); Q-915 and the runbook say so; Lows 2 to 5 and the four nits as texts; Q-926 (6) records Eldon's side's yes on the general word with its two open conditions for the next audit storage change (also in the PLT-028 row).
