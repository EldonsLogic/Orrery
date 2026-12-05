# Session log: dsc-028-line-by-line-round-2

Date: 2026-12-05
Author: eldon
Tool and model: claude-code / opus-5-5
Plan IDs: DSC-028

## Summary
Eldon's line-by-line review of PR #510, round 2: only the changes since his review at bd6b50fa (18 items, 5 Risky), with an independent second-model review of the Risky items. Defects fixed, tests first (5 new tests red, then green).

## Files touched
- contracts/shipping-connector.schema.json: a `shared_secret` webhook can no longer apply anything out of `delivery_failed`, `returning` or `exception` (the prose said so; the schema allowed three exits); `payloadHash` leaves out the platform-set `shipmentStatus`, so a retried cancel replays; a cancel of a terminal shipment is refused.
- contracts/shipping-connector.md: section 5 and SHP-008 match; section 10 records the accepted residual risk of forged forward webhooks and the cancel and hash rules.
- docs/decisions/ADR-0090-shipping-connector.md (Proposed): decision 9 says the same.
- connectors/shipping/fixtures/: cancel `payloadHash` values and the duplicate-COD-line `contentHash` recomputed by the canonical rule.
- contracts/tests/test_shipping_contracts.py: webhook-applied matrix pinned to six forward moves; canonical payloadHash and contentHash checks; terminal-cancel and residual-risk checks.

## Decisions
- ADR-0090 decision 9 refined (still Proposed).

## Tests
- `pytest contracts/tests -q`: 191 passed. check_docs, check_repo_hygiene, check_plan_independence, check_contracts: OK.

## Tokens or cost
Unknown.

## Next step
- Partner review of #510; the G2 adapter row (cancel re-read rule) and SEC acceptance of AP-SHP-01 to 04; Q-776.
- Advisor follow-up: idempotent repeat answered from the stored result before schema or SHP-013 checks (schema rule and section 10), so a retried cancel replays.
