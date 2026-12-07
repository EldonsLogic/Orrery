# Session log: fix-519-platform-outage-order

Date: 2026-12-07
Author: eldon
Tool and model: claude-code (Claude Opus 5.5; second read by Claude Sonnet 5.5)
Plan IDs: SEC-030

## Summary
Closed the partner's new Medium from the fix-check at f2a6e9ae: ADR-0092 6.8 gave two incompatible instructions for a tenant recovery during a platform-chain outage (list set-aside `not_started` closures as `unknown`, and recover the platform chain first). Now a tenant statement that sets aside any `not_started` closure, listed either way, needs a platform evidence record, so it is signed only after the platform recovery; a tenant with no such closure may recover during the outage. Every tenant recovery gets a platform recovery notice record, written after the platform recovery when needed and before any staff action. Added a fault test with both chains broken at the start. Merged origin/main and retargeted the PR base from `sec-030-audit-store-port` to `main` (#507 is merged; the stale base made the trail check count main's own logs).

## Files touched
- docs/decisions/ADR-0092-audit-chain-format-tenant-scope-head-anchor.md: 6.8 outage order, evidence record for `unknown` listings, recovery notice record, verifier resolution, fault test.
- docs/decisions/ADR-0092-audit-chain-format-tenant-scope-head-anchor.md: 3.3 and 6.8 approver commitment (Eldon's decision), with tests.
- docs/log/2026-12-07-eldon-claude-code-fix-519-platform-outage-order.md: this log.

## Decisions
- Wait, never downgrade: a platform outage never turns a provable `not_started` closure into `unknown`; only the affected tenant waits (it is already blocked by its own broken chain). Rejected: proceed with `unknown` (permanent evidence loss), verifier-blind routine refusal only.
- Eldon's decision (2026-12-07, "Use a commitment"): a tenant chain's recovery statement carries a salted approver commitment instead of approver ids and recovery `key_id`s; the values sit in a restricted recovery approval opening in the export location, read only by the recovery approvers and the off-box verifier. The platform chain's own statement keeps them. Own commit.

## Tokens or cost
Unknown.

## Next step
Partner fix-check of the new 6.8 text and the approver commitment (SEC-030).
