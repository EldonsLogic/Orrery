# Session log: plt-028-slice-3

Date: 2026-12-27
Author: partner
Tool and model: claude-code / Claude Opus 5.5 (author of the code); committed by the coordinator (Claude Opus 5.6)
Plan IDs: PLT-028

## Summary
Slice 3 of the gateway audit spool: the start check of `spool-late.db` (4.4 step 2, 7.4), the chain of a record found in a stopped file (2b-9 question 2, answer (a), asked, not decided) and the two open Lows of #1114. Nothing is merged, delivered or deleted: that is the 7.4 drain (slice 4).

## Files touched
- New `late_start.py`: the late file read under its own `.lock`, read-only, never changed. Absent: as before. Empty (no table, and a `-wal` absent or without a byte): passes and is kept for TX10 (question 1). Rows: `failed_closed` (`late_file_present`), each row checked (binding, `seq` null, this instance, key in `used_keys` and loading, MAC) and compared with the tenant file (same result with a verified chain: one record; another result: reported). Also run, as a report only, after a `.failed` marker. Own reasons for files that cannot be ours; a held lock or a passing read error stops the start without a marker.
- `spool.py` (wiring only), `late.py`: the look in the stopped file needs the found row's chain too (`outcome_unverified_in_main_file`); the `.corrupt` marker before the first late row no longer keys on the pin (an adopted file has one); `close()` gives a transient TX10 failure its second try (#1114 L1).
- README condition 11, runbook rows. The spec: unchanged.
- Tests: new `test_plt_028_audit_spool_slice3.py` (22 tests, L2 pins included); four older assertions follow the new behaviour (an empty late file passes; a touched 0644 late file is `late_file_not_ours`; a planted equal row no longer settles).

## Checks
29 one-line breaks in one scratch copy: 27 red by their named test; 2 survive (read-only mode, no checkpoint on close: each alone changes no byte). Before done, the advisor's read found three holes, each probed and confirmed: a damaged late `-wal` read as empty (the start served), a planted row with a key that is no text stopping every late write (new in this slice), and errors of the check escaping unnamed; all three fixed and pinned. Test files and repo checks: see the result file.

## Questions (recommended answer in the PR text)
1. An empty late file: pass and adopt it. 2. A late lock held at start: stop without a marker. 3. Keep the start's mode rule for the late file (owner only, one name).

## Next step
Review of this slice (Eldon's line-by-line, RULES 42); then slice 4: the local half of leaving `failed_closed` (7.4).

## Fix round 1 of #1116 (RULES 42 round 1: 3 High, 2 Medium, 5 Low)
- H1: an empty late file is no longer adopted: no row that can be read fails closed (`late_file_empty`), since a `-wal` cut to 0 bytes looks the same (question 1 rewritten: refuse, recommended). Adoption removed from `late_start.py` and `late.py`.
- H2, H3: new `file_guard.py`: every file and side file (late and tenant) plain, one name, owner-only, no `-journal`, by `lstat` before any open and again before SQLite's first statement; also after a `.failed` marker, and in `late.py`'s look in the stopped file before TX10 (probed: a pipe at the `-journal` hung it with the writer lock held; older than this slice). `readonly_shm=1` probed and dropped (a damaged `-wal` became `SQLITE_PROTOCOL`, a start loop).
- M1, M2, L1, L5: rows judged before any compare; the page says what was read and what is not known (a tenant file not read, a compare stopped half way, the `-wal` bytes after its last readable commit, or none readable beside rows, from a walk of the log); the true count past the 7.4 bound.
- L2 to L4: README condition 11 and runbook rows (`late_file_empty`, `late_file_sqlite:*`, what the guard checks).
- Tests: new `test_plt_028_audit_spool_slice3_fix1.py` and `..._fix1_reads.py` (29 tests; pipe cases in a child process with a 60 s limit); the 2b-8 SIGKILL test expects `late_file_empty` again. On HEAD 9e00c1ca1 the first 16 were red (H1 served, H3 hung). 40 one-line breaks of the final code: 39 red by a named test, 1 harmless (see the result file). 738 tests OK.

## Fix round 2 of #1116 (fix-check of round 1: 1 Medium, 3 Low, 5 pins), written by Claude Opus 5.5
- N1: the tenant `-wal` is walked too (`file_guard.wal_walk(..., older_frames_read=True)` in `_tenant_view`, before SQLite opens the file, same 64 MiB bound; above it not walked and said). An older log's frames behind the last commit (the usual state of a file that checkpoints: probed, 78,280 bytes on a healthy log) count as read only if every one has a second salt not the log's and a first salt 1 to `sequence` below it (probed over 3 restarts, a reopen, TRUNCATE and RESTART); anything else is paged "the tenant -wal holds N bytes after its last readable commit: twins and used keys there may be missing". A tenant `-wal` with no commit says twins were looked for in the main file only. Reproduced first on 0843dd2cc: a twin in a flipped or cut last commit gave "0 also in the tenant file" and no caveat.
- N2, N3: words only. README and the `late_file_empty` runbook row: a full disk in the first late write of a graceful stop also ends the instance (the file is created before any COMMIT); a header-only or table-less readable `-wal` is `late_file_empty` too; no way out is written yet (slice 4). A late file restored with mode 0640 or 0644: `late_file_not_ours`; set back to 0600 the next start pages the rows (probed) but does not serve.
- N4 and the five survivors: one named test each in `..._fix1_reads.py` (10 new tests there). 15 one-line breaks of the new code: 14 red by a named test; 1 harmless (the identity check of the walked tenant `-wal`: the look before SQLite's first statement refuses the same swap). 748 tests OK, also with a clock of 200 s after boot.
- Time: the walk of a restarted tenant `-wal` of 59 MiB took 1.6 s (a start with a late file may now make two walks, the second after the late lock is released). Advisor's read before done (2nd call): wording only (README condition 11 and the runbook rows for a `-wal` with no table, the 0640/0644 restore for the side files too, and the three tenant `-wal` sentences explained in the `late_file_checked` row); done.
