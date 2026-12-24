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
