# Session log: web-046-cod-shipping

Date: 2026-12-16
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: WEB-046

## Summary
WEB-046 second slice: delivery choice through the shipping contract and cash on delivery, on fixtures and fakes. WEB-046 stays `doing`.

## Files touched
- web/storefront/src/service.mjs, fakes.mjs, service.test.mjs: delivery options and choice, cash on delivery, refusals (tests first: 15 failed; 45 pass after review fixes)
- web/storefront/fixtures/shipping.json, stores.json: synthetic courier connections, `codMaxMinor`
- web/storefront/messages/{ar,en}.json, README.md: refusal texts (Arabic needs the founder's copy check), contract gaps

## Delegated review (Opus, read-only)
No high findings. 1 delivery not required: fixed. 2 sandbox couriers offered: fixed (opt-in). 3 cash on a near-ended hold: fixed (10 minute minimum); the hold still cannot be extended (contract gap). 4 `payment_started` wording: fixed. 5 region text for non-EGP stores: fixed. 6 retry text on a permanent state: wording fixed, outage and no courier still share one code. 7 online payment did not re-check delivery: fixed. 8 rate limit on delivery calls: recorded in the README, no HTTP surface yet. 9 test gaps: added; the fixture check covers keys and enums, not full schema validation (no validator here).

## Decisions
- Opus review fixed here: delivery required for shipping stores, sandbox couriers opt-in, minimum hold for cash, message wording. The storefront creates no shipment (shipping contract section 3). Cash on delivery is off until a store sets a limit.

## Tokens or cost
Unknown.

## Next step
WEB-046: HTTP surface and pages, durable storage. Contract gaps in the README (hold conversion, order hand-off, delivery quote) before WEB-049.
