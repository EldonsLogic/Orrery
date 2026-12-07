# Session log: gov-087-record-ownership

Date: 2026-12-05
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: GOV-087

## Summary
Designed the record-owner table and the outbox and per-provider reconciliation for ADR-0076 item 7, and proposed ADR-0096 to accept them.

## Files touched
- docs/architecture/record-ownership.md: new; record-owner table (engine, provider, authority, Seshna, people and pay facts), ERP-009 outbox extension rules, relay and event-store rules, provider submission attempts and unknown outcomes, inbound callbacks, one reconciliation job per provider, open founder decisions.
- docs/decisions/ADR-0096-record-ownership-outbox-and-provider-reconciliation.md: new, Proposed.
- docs/decisions/INDEX.md: ADR-0096 row.
- docs/PLAN.md: GOV-087 todo to doing to done.

## Delegated tasks
- Fetch agent (web): transactional outbox pattern, the engine framework's database transaction page, Stripe idempotent requests; result: cited with access date 2026-12-05 in the design doc.
- Advisor (Opus, read only), before the approach: found that the engine outbox already exists (ERP-009), that its entity list lacks phase-1 money doctypes, and gaps on restores, payouts, refunds, FX, webhooks and the storefront reservation owner; all folded in.
- Advisor (Opus, read only), before done: 9 findings (certified-component posting against ADR-0027, writing jobs, ADR-0076 item 24 storefront wording, re-usable payment reference after restore, ERP-029 and event-store status overstated, dead-letter wording, journal tamper design, order owner after hand-off); all fixed.

## Decisions
- ADR-0096 (Proposed): extend ERP-009 rather than add a second engine outbox; sequence at append; attempt-first provider calls resolved only by reading; reconciliation jobs never post or reverse on their own.

## Tokens or cost
Unknown.

## Next step
Partner review and Tier 3 line-by-line on the PR; founder decisions in record-ownership section 8; GOV-086 carries the no-mid-operation-commit rule and rollback tests.
