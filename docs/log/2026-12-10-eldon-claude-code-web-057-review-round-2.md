# Session log: web-057-review-round-2

Date: 2026-12-10
Author: eldon
Tool and model: claude-code (Claude Opus 5.5, advisor Opus 5.5)
Plan IDs: WEB-057

## Summary
Fixed the partner's review of PR #627 (WEB-057 port conformance suite): H1, M1-M5 and L1, L3-L7 in the same PR, tests first; L2 documented instead of enforced.

## Files touched
- `web/public/src/conformance.mjs`: six new checks (unknown and wrong-kind refs refused; revoked after use refused; single use under concurrent calls; pay redirect belongs to its invoice; unsubscribe takes effect; storefront lookup); revoked accept records nothing; revoked unsubscribe must be alerted; `CHECKS` frozen to the leaves; new `assertConformance`.
- `web/public/src/fixture-port.mjs`: harness gains `seed.storefront`, `subscribed(ref)`, `checkout(redirectUrl)`; unsubscribe opts the contact out; storefront answers only seeded slugs.
- `web/public/src/conformance.test.mjs`: 13 new mutations (one or more per new rule, plus time and locale for L7), freeze and `assertConformance` tests.
- `web/public/README.md`: suite description, harness shape, fresh store per check, and what passing does not prove (tenancy, pay host rule, idempotency per (ref, revision) pending Q-844).

## Decisions
- L2 (pay host rule in the suite): not enforced in the suite, to keep `./conformance` free of the handler import; the handler already refuses any other host with 503. Stated in the README.
- L4: Q-844 left open; the suite still requires `ok` for a second accept link, as the contract reads today.
- L5: revoked unsubscribe must be alerted, as `handler.mjs` already says for every `unknown`.
- PLAN.md not edited (stacked PRs #630, #637, #640 sit on it); WEB-061 reads the README contract.

## Round 3 (line-by-line at 7dc5e244, partner approval N1)
- P1: `revoked-after-use-refused` now re-tries the same unsubscribe and accept links after revocation, and revokes after a `stale` answer (then accept answers `unknown`, nothing recorded); two mutations.
- P2: `unknown-and-wrong-kind-refs-refused` asserts the contact, document and invoice are unchanged after the refused calls; one mutation.
- N1: PR description restored to the WEB-057 text. P3, P4 informational, no change. 91 tests pass.

## Tokens or cost
Unknown.

## Next step
Partner re-review of #627. The stacked #640 preview harness gives every ref the same checkout URL and seeds no storefront, so its conformance run will need `checkout` and `seed.storefront` once #627 lands there.
