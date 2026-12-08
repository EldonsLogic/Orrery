# Session log: fix-510-m1-poll-pending

Date: 2026-12-07
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: DSC-028

## Summary
Fixed the partner's fix-check finding M1 on #510 (both steps) and synced the `SHP-008` catalog row.

- Step 1: `pollIntervalMinutes` is required for every webhook mode (schema `webhook.required`; the poll-only condition is deleted). The Bosta push fixture and the four invalid capability fixtures carry it; each invalid fixture still fails only for its own reason (checked leaf by leaf). `.md` section 2 and section 5 say a push connection also runs the scheduled poll, which picks up any change a suppressed trigger missed.
- Step 2: "pending" is defined (queued until stored, failed or timed out, never without end); an event during a pending lookup marks the shipment and exactly one more lookup runs after it (at most one pending and one queued); a lookup the budget cannot serve waits, not dropped. Same wording in `.md` section 5, schema rule, ADR-0090 item 9 and the `SHP-008` row.
- Tests: pins moved to the new sentences; new `test_a_push_connection_must_also_poll`.
- Checks: `contracts/tests` 449 passed; check_contracts, check_docs, check_repo_hygiene, check_plan_independence pass.

## Files touched
- contracts/shipping-connector.schema.json: `pollIntervalMinutes` required, poll-only `if` removed, SHP-008 rule text
- contracts/shipping-connector.md: capability row, section 5 lookup bound, SHP-008 row, changelog
- docs/decisions/ADR-0090-shipping-connector.md: item 9 pending definition
- contracts/tests/test_shipping_contracts.py: pins and one new test
- connectors/shipping/fixtures/shipping-capability-bosta-sandbox.json and four invalid capability fixtures: `pollIntervalMinutes`

## Decisions
- None new; refinement of ADR-0090 item 9 (Proposed). Tier 3: needs the partner's fix-check.

## Tokens or cost
Unknown.

## Next step
Partner fix-check of #510 M1 (DSC-028).
