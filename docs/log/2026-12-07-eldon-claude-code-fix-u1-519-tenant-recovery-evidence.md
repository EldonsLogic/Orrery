# Session log: fix-u1-519-tenant-recovery-evidence

Date: 2026-12-07
Author: eldon
Tool and model: claude-code
Plan IDs: SEC-030

## Summary
Closed the partner's OPEN Medium from the fix-check at cae072be: a tenant recovery statement or recovery closing record no longer carries the platform export number or hash. The two-chain evidence goes into a restricted recovery evidence record on the platform chain; the tenant side carries its own export, the proof hash and a SHA-256 commitment to that record, which the verifier resolves.

## Files touched
- docs/decisions/ADR-0092-audit-chain-format-tenant-scope-head-anchor.md: 3.3 (what a tenant reads of a recovery), 6.6 evidence sentence, 6.8 evidence rule and tests.

## Decisions
- None new beyond the ADR text (still Proposed).

## Tokens or cost
Unknown.

## Next step
Partner fix-check of SEC-030 (#519); founder line-by-line and security approval.
