# Session log: plt-028-2b6d-file-check

Date: 2026-12-24
Author: partner
Tool and model: claude-code, Claude Opus 5.5 (builder of coordinator 230)
Plan IDs: PLT-028

## Summary
PLT-028 slice 2b-6d: the audit spool checks its own file before every write and stops at once (Q-927 (5), the partner's answer of 2026-12-23, "Security log file: A"; Eldon's answer still asked). Stacked on #920.

## Files touched
- services/gateway/spool/spool.py: `_main_file_now` (one `stat` of the main file and one of its `-wal`), `_check_main_file` before `BEGIN` of every transaction and after its `COMMIT`, in `_transaction`, TX0 and `close()`; `_stop_for` (replaced: `fenced`; gone, cut, `-wal` gone or replaced: `corrupt` with the `.corrupt` marker); the second look at `close()` names what it found (D10).
- services/gateway/spool/reads.py: the WAL truncation runs the same check first and around its checkpoint (`_truncate_check`).
- services/gateway/spool/prune.py, docs/specs/gateway-audit-spool.md 6.3: "handed to the pager" (L2 of the check of #920).
- docs/specs/gateway-audit-spool.md 3 and 7.3: the rule of the check.
- services/gateway/spool/README.md 12, 18, 20: the rule, the size rule's dependence on `auto_vacuum` off, D3, the pager must never call the spool (L1), D5, D10, D16, D17 met.
- docs/open-questions.md Q-927: what point (5) now does and what stays open.
- services/gateway/tests/test_plt_028_audit_spool_slice2b6d.py (new); test_plt_028_audit_spool_slice2b6b2.py: the expectations this answer changes (named in the PR text).

## Tests
- `test_plt_028_*` (14 files, both locks): 401 OK; `test_edge_gateway`: 45 OK. Mutations in a scratch copy: 9 of 9 caught. Check cost: median 6.6 us, p99 10 to 15 us per look (a note, not gate evidence). check_docs, scan_secrets, check_repo_hygiene, check_plan_independence: clean.

## Decisions
- A gone or cut file leaves `.corrupt`: coordinator's choice under the partner's overnight delegation (2026-12-24), to confirm; Eldon's answer asked. A replaced file leaves no marker (open, Q-927 (5)).

## Tokens or cost
Unknown.

## Next step
PLT-028: Eldon's answer on Q-927 (5) and the marker of a replaced file; README 19 waits for SEC-008.

## Push answering both reviews of #934 (builder of coordinator 233, Claude Opus 5.5)
The round-1 review (Claude Sonnet 5.5, same vendor) and Eldon's line-by-line of 27b20be4.
- `spool.py`: the look after `COMMIT` runs before the in-memory state settles, and settles only if the file still serves (M1); a symbolic link at the path is refused at start as `corrupt`, `main_file_symlink`, no marker (L1); a `stat` that fails with anything but "not found" pages `main_file_unseen` once (L3, also at TX0).
- `stops.py`, `constants.py`: the `.corrupt` marker of a gone or cut file is written only while the lock file at the path is the one this writer holds (trap (i)); else withheld and paged.
- `prune.py`: `_count` bounded below 2**63 (Eldon's item 9, L2). `reads.py`: his item 29.
- Spec 1, 3 and 4.4 step 2 (his item 3), README 12, 18, 20 (his items 6, 7, 8), Q-927 (his item 2).
- Tests: `test_plt_028_audit_spool_slice2b6d_fix1.py` (new): M1 for TX9 tenant and preauth, TX4 and the id given back by the undo; L1; L3; T1; T2; item 40 (= T3); item 9; trap (i). The trace guard clears its flag after `COMMIT` and checkpoints (L5).
- Not in this push, by the coordinator's change of brief: the marker of a replaced file (option (a)); it waits for Eldon's item 54 and is parked as a patch outside the repo.
- Tests at the final state (both locks): `test_plt_028_*` (15 files) 415 OK; `test_edge_gateway` 45 OK. Mutations in one scratch copy, with a baseline that passes: 14 of 14 caught. check_docs, scan_secrets, check_repo_hygiene, check_plan_independence: clean.
- Next slice (Eldon's list): his items 5, 14, 16 and 20, the other three tests of his item 40, and his item 54 with the parked marker of a replaced file.
