# Session log: sec-030-line-by-line-fixes

Date: 2026-12-04
Author: eldon
Tool and model: claude-code (Opus 5.5)
Plan IDs: SEC-030

## Summary
Applied the 8 changes from Eldon's line-by-line review of #507 (items 1, 4, 6, 7, 8, 11, 12, 13, option A each), tests first; 35 audit-store tests pass on Python 3.12 and 3.15.

## Files touched
- services/control-plane/auditstore/ports.py: a hostile Mapping is refused as `AuditInputError` (item 6); `RecursionError` on a stored body maps to `AuditIntegrityError` (item 7).
- services/control-plane/auditstore/fake.py: an armed write fault is taken at the start of every append, under the lock, so it applies to exactly one call (item 8); `FakeTamperer.append_row` and `drop_anchor` (item 12).
- services/control-plane/auditstore/conformance.py: `\u202e` escape (U+202E) instead of the raw bidi character (item 11); `HostileMapping` in the bad payloads (item 6); extra row past the anchor, anchor deleted, non-canonical body and 100,000-deep body tests on verify, read and append, plus a direct `verify_chain` body-form test (items 7, 12); `Tamperer.append_row` and `drop_anchor`; a pinned chain for `TENANT.SA:01` with Arabic payloads at seq 0 to 2 through the store (item 13). Its hashes come from a separate hashlib and json script, not from this package.
- services/control-plane/tests/auditstore/test_fake_conformance.py: an armed fault is consumed by a refused append (item 8).
- docs/PLAN.md: SEC-030 says "Tier 3 (Eldon 2026-12-04, Q-754)" and stays `doing`, merged with #502's row text (item 1); SEC-008 carries the partner's points 9 to 11, the idempotency key, case-sensitive collation, the float and 512-bit verifier limits and the storage-level permission test (items 4, 11).

## Decisions
- None new; Eldon's choices are in his review comment on #507.

## Tokens or cost
Unknown.

## Next step
Eldon re-check of #507, partner review; SEC-008 starts after ADR-0092 (#519).
