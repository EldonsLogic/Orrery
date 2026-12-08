# Session log: sec-030-adr-sam-review-fixes

Date: 2026-12-05
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: SEC-030

## Summary
Fixed the partner's review of PR #519 (ADR-0092) at `6ae4daa5`: 1 High, 5 Medium and 6 Low findings. Merged the #507 branch tip `6c57c2ea` (floats are now refused in code) and answered every point on the PR.

## Files touched
- docs/decisions/ADR-0092-audit-chain-format-tenant-scope-head-anchor.md:
  - Exports: per-tenant export numbers, and each export chained to the previous one's hash. The exporter verifies against the previous export before it signs (4.5).
  - Off-box verifier: checks every retained export, fails on a stale export, and pins the key and algorithm per `key_id` (4.6). Exports are kept for the audit period (4.7).
  - No staff id in the tenant chain (3.3).
  - v1 and v2 in production (5.5). Same idempotency key with another payload is refused (5.2).
  - Escape rule and three new known-answer vectors (2.5, 2.6). RFC 8785 and ECMAScript sources with access dates.
  - SEC-008 ADR duties: dual write, payload content and opaque actor, recovery without editing rows (6.6 to 6.8). Tense fixed for #507.
- docs/open-questions.md: Q-769 points at 4.3 to 4.7 and adds the export maximum age.

## Delegated tasks
- Advisor (Opus, read-only) on the security approach. Its additions, all applied:
  - chain each export to the previous export's hash
  - counts never fall
  - read exports off-box and alert off-box
  - keep exports for the audit period
  - recovery needs break-glass approval and an immediate signed export
  - trusted key list outside the store's roles

## Decisions
- None new. Recommendations for Eldon are in the PR reply.

## Tokens or cost
Unknown.

## Next step
Before SEC-008, #507 or SEC-008 adds the three 2.6 vectors to `conformance.KNOWN_ANSWERS`. Then Eldon's line-by-line re-check and the partner's re-review.
