# Session log: web-046-http-surface

Date: 2026-12-25
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: WEB-046

## Summary
The storefront can be reached over HTTP on this machine and in tests: from the catalogue to a confirmed cash on delivery order, on contracts and fixtures only. The row stays `doing`.

## Files touched
- `web/storefront/src/http.mjs`, `limits.mjs`, `server.mjs` (new): routes, store by host name, cart cookie, limits per visitor, per store and in total, bot check port, local server.
- `web/storefront/src/service.mjs`: stock release on cancel, the cash total shown before it is confirmed, a visitor's part of each cap, time limits on every port, and the open findings of #682 and #741.
- `web/storefront/src/fakes.mjs`, `fixtures/stores.json`, `messages/{ar,en}.json`, tests, `README.md`.
- `web/eslint.config.mjs`: the storefront's files know `Request` and `Response`, as the public pages do.
- `docs/PLAN.md`: what the WEB-046 row still owes.

## Findings of earlier reviews
- #682, closed: contract version (0.5.0, and a test reads it from the contract), end time only as a contract timestamp, unusable store limits, late stock replies, numbers in messages. Open: a checkout whose first call never arrived (needs a way to read a payment).
- #741, closed: a courier that is gone (found before stock is held; cancelling opens the choice), the cash total before the confirmation, the choice copied once, courier names, the text near the end of a hold, header and limits comments, the row's text, the test for the stored order's copy. In the README as owed: name, phone and address.

## Decisions
- None new. ADR-0076 items 10, 21 and 24; tenant from the host as in `docs/architecture/tenancy-and-identity.md`.
- Payment status left out: the contract has events but no read, and which state frees a cart is a money rule.

## Tokens or cost
Unknown.

## Next step
Security review by a different model, then WEB-046: payment status, storage with outbox, store pages. The contract gaps in the README need the partner's agreement.
