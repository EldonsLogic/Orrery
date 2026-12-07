# Session log: sec-030-adr-fable-review-fixes

Date: 2026-12-05
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: SEC-030

## Summary
Fixed the independent Fable review of PR #519 (made at `6ae4daa5`). H1 (stale head), H2 (v1 status), M1 (escape rules), M3 (per-tenant export number) and L1 (who verifies) were already fixed at `bf6703a4`. This round adds the rest.

## Files touched
- docs/decisions/ADR-0092-audit-chain-format-tenant-scope-head-anchor.md:
  - One domain per chain unless the v2 ADR defines a migration rule (H2).
  - Vectors at seq 10 and 11 (a BMP key above U+D7FF next to a non-BMP key, and 32 nesting levels), computed on the #507 port, plus the copy test as a #507/SEC-008 step (M2, L2).
  - The signed head bytes are length-prefixed under the domain `seshna.audit.head.v1`, and a revoked `key_id` never validates a later export (M4).
  - The dual write is all or nothing, with the shared `auditId` hashed in both events (M5).
  - Cites #513's tenant pattern (L3).

## Decisions
- None new.

## Tokens or cost
Unknown.

## Next step
On #507 or in SEC-008, add the five 2.6 vectors and the copy test to `conformance.KNOWN_ANSWERS`. Then Eldon's line-by-line re-check.
