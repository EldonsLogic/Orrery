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
