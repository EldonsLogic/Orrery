# Session log: plt-028-release

Date: 2026-12-30
Author: partner
Tool and model: claude-code / opus-5.5
Plan IDs: PLT-028

## Summary
Built the founders' release of an audit spool file that cannot be proven whole (Q-1028, option A): without it the destroy refuses as #1145 built it, and now also a main `-wal` with no commit; with both founders' release for exactly that file, its digest and its gaps, the file goes and its keys can retire. Builder sub-agent of the coordinator; two advisor calls.

## Files touched
- services/gateway/spool/release.py: new; the release, its checks, the note kept in the marker.
- services/gateway/spool/destroy.py: gaps found in today's order; the release checked, told and kept in `.destroying`; `.corrupt` unlinked when released; `release_facts` for the people who sign; main `-wal` `no_commit` refused.
- services/gateway/spool/file_guard.py: `marker_whole` checks the release part.
- services/gateway/tests/test_plt_028_audit_spool_release.py: new (GLB-T102).
- docs/specs/gateway-audit-spool.md: 4.5 note, 7.4 step 3a, 8 GLB-T102.

## Decisions
- None by this session. Readings marked (P) in 7.4 step 3a and `release.py` wait for the founders (signers fixed in code, one writing each, 7 days, a sealed copy for a file never drained, where the copy lies).

## Tokens or cost
Unknown.

## Next step
PLT-028 stays `doing`: README condition 21 and the Q-1028 row text are with the coordinator (another builder holds the README); a different-model review of this change (Tier 3); then the README 20 (a) patch.
