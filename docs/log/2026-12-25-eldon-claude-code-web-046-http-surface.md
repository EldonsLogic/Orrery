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

## Findings of this pull request's first review (Claude Sonnet 5.6: 1 Medium, 7 Low), all taken in
- M1: a cart starts with its first item; a full store drops the oldest cart of the visitor who has the most, never one with an order or with an order being placed.
- L1: the README states the whole effect of a lost first checkout call. L2: the cash limit has its own code, `cod_full`. L3: the cash refusals say "Contact the store"; outside local mode online payment answers `payment_closed` (the refusal itself is unchanged).
- L4: a cancellation while an order is being placed answers `order_pending`. The review named the wait for the courier list; the wait for the bot check had the same fault and is covered too. The cart is locked during both waits. Two more cases of double clicks, found by the new tests: an order could lose its courier when two clicks got different courier lists, and a cancellation could be followed by the second click's new order.
- L5: comment and README say that holds are counted, not units. L6: a visitor gets twice one store's limit in all stores together. L7: the pull request text names finding 4 of the #682 security review (caller `system`) as open.

## Findings of the partner side's review (2026-12-26, Claude Sonnet 5.5: 1 Medium, 4 Low)
- Medium: outside local mode an order starts only where cash can finish it (EGP store, issuer, cash limit; cart with a courier that takes cash; a place left for a cash order); otherwise it is refused before stock is held. Two tests that let the QAR store, and an Egyptian store with an issuer alone, place such an order now assert the refusal or use a store that can finish it. A total above the store's cash limit still shows only after the hold: the books side prices an order that exists.
- Low 2: the README says the flood rule is owed and has no owner; Q-1002 asks both founders. Low 3: local mode only with `STOREFRONT_MODE=local`, also in the README's start line. Low 4: the checks that cost nothing come before the person check and again when the order is saved.
- Low 5: answered in words in the README. Ids that say nothing would change the choice in every layer above, so they stay owed with the contract's list of connections.

## Decisions
- None new. ADR-0076 items 10, 21 and 24; tenant from the host as in `docs/architecture/tenancy-and-identity.md`.
- Payment status left out: the contract has events but no read, and which state frees a cart is a money rule.

## Tokens or cost
Unknown.

## Next step
Security review by a different model, then WEB-046: payment status, storage with outbox, store pages. The contract gaps in the README need the partner's agreement.
