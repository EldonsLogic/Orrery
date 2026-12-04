# Session log: sec-030-adr-audit-chain

Date: 2026-12-04
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: SEC-030

## Summary
Wrote ADR-0092 (Proposed) for the audit chain format `seshna.audit.v1`, tenant scope and head anchor that PR #507 defined provisionally, as Eldon asked after Sam's #507 review item 6. Stacked on #507 (branch `sec-030-audit-store-port`).

## Files touched
- docs/decisions/ADR-0092-audit-chain-format-tenant-scope-head-anchor.md: new ADR.
- docs/decisions/INDEX.md: row for ADR-0092.
- docs/open-questions.md: Q-755 to Q-759 (floats, tenant-less events, off-box signed head, idempotency key, server-set time and actor).

## Delegated tasks
- Advisor review (Opus, read-only) of the ADR before finishing; result in the PR description.

## Decisions
- ADR-0092 (Proposed). ADR number checked against main and every open PR branch (ADR-0091 is #515); Q numbers checked the same way (Q-754 is on #502).

## Tokens or cost
Unknown.

## Next step
Sam's security review and Eldon's line-by-line on the ADR PR; SEC-008 writes its own ADR answering Q-755 to Q-759.
