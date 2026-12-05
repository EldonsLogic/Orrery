# Session log: sec-024-479-round2-fixes

Date: 2026-12-04
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: SEC-024

## Summary
Review round 2 on #479: fixed M1 to M5, findings 1, 5, 6, 12, 16 and Low L1, L2 in ADR-0087; corrected Q-735 and Q-737 for the closed #277. Left findings 3, 7 (Q-737), 9 (partner rows) and Low L3, L4 for the founders.

## Files touched
- docs/decisions/ADR-0087-regional-role-assignment-store-design.md: read-key certification and revocation, monotonic apply, lazy HMAC rotation, home region in `tenant_state`, enrolment gate column, writer list, pinned founder keys, #277 wording
- docs/open-questions.md: Q-735 and Q-737 wording for the closed #277
- docs/log/2026-12-04-eldon-claude-code-sec-024-479-round2-fixes.md: this log

## Decisions
- None beyond ADR-0087 (Proposed).

## Tokens or cost
Unknown.

## Next step
Founders: Q-737 (retention vs crypto-erase), partner rows (Q-736), line-by-line review of ADR-0087.
