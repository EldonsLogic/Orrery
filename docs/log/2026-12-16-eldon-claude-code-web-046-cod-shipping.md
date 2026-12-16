# Session log: web-046-cod-shipping

Date: 2026-12-16
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: WEB-046

## Summary
WEB-046 second slice: delivery choice through the shipping contract and cash on delivery, on fixtures and fakes. WEB-046 stays `doing`.

## Files touched
- web/storefront/src/service.mjs, fakes.mjs, service.test.mjs: delivery options and choice, cash on delivery, refusals (tests first: 15 failed; 44 pass after review fixes)
- web/storefront/fixtures/shipping.json, stores.json: synthetic courier connections, `codMaxMinor`
- web/storefront/messages/{ar,en}.json, README.md: refusal texts (Arabic needs the founder's copy check), contract gaps

## Decisions
- Opus review fixed here: delivery required for shipping stores, sandbox couriers opt-in, minimum hold for cash, message wording. The storefront creates no shipment (shipping contract section 3). Cash on delivery is off until a store sets a limit.

## Tokens or cost
Unknown.

## Next step
WEB-046: HTTP surface and pages, durable storage. Contract gaps in the README (hold conversion, order hand-off, delivery quote) before WEB-049.
