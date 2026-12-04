# Session log: dsc-028-shipping-connector

Date: 2026-12-04
Author: eldon
Tool and model: claude-code (Opus 5.5; advisor review by Opus subagent)
Plan IDs: DSC-028

## Summary
Shipping connector contract 0.1.0 and ADR-0090 (Proposed): one courier contract (create shipment, label, tracking, COD remittance), Egypt first, Bosta and Aramex UNVERIFIED until sandbox; conformance test written first and failing, then made to pass. Stacked on PR #436 (gov-080-module-foundation-rows); row flipped blocked to doing since ADR-0076 merged in #392.

## Files touched
- contracts/shipping-connector.md, contracts/shipping-connector.schema.json: the contract (six objects, risk rows proposed, catalog SHP-001 to SHP-012).
- contracts/tests/test_shipping_contracts.py: conformance tests (valid pass, each invalid fails for its named reason, doc and schema agree, no secret, clear address or float money, couriers marked UNVERIFIED).
- connectors/shipping/fixtures/: 9 valid and 27 invalid fixtures (synthetic).
- docs/decisions/ADR-0090-shipping-connector.md, docs/decisions/INDEX.md: new ADR. Number 0090 chosen because 0088 was the highest on main and open PRs and DSC-027 was writing its ADR at the same time (left 0089 free).
- docs/PLAN.md: DSC-028 blocked to doing.

## Decisions
- ADR-0090 (Proposed, Tier 3: credentials, untrusted webhooks, third-party money). AP-SHP-01 to 04 proposed for SEC, not written into the action-policy table.
- Events not registered in contracts/events.md yet (outside this row's paths); the G2 adapter row registers them.

## Advisor review (Opus)
- Fixed: COD shipments always need a human confirmation; origin and requestedBy agree; prepaid is R2, COD R3; R4 connect names two humans; one secret per slot; COD refused without codSupported; webhook replay window; providerEventId only for webhooks; remittance dedup (SHP-007); tests now check each code has a catalog row.
- Open: Qatar couriers not researched (row asks for it; research path is outside this task's paths), so DSC-028 stays doing.

## Tokens or cost
Unknown.

## Next step
- Partner review and a security review by a different model on the PR.
- Sandbox access to Bosta and Aramex (customer or Seshna test account) to clear the UNVERIFIED points; Qatar courier research; a G2 adapter row.
