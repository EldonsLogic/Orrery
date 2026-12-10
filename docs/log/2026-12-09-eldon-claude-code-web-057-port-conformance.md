# Session log: web-057-port-conformance

Date: 2026-12-09
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: WEB-057

## Summary
Exported port conformance suite for the public pages, an in-memory fixture port that passes it, and mutation tests showing a broken fixture fails each rule (WEB-057 done; the gateway run is WEB-061).

## Files touched
- web/public/src/conformance.mjs: eight checks (revoked refs, single use repeat, single use keyed on (ref, nonce), payStart idempotent until paid, used only when paid, unsubscribe unknown alerted, accept stale refused, accept records the proven revision) and `runConformance`.
- web/public/src/fixture-port.mjs: reference port plus harness (seed, alerts, acceptance), synthetic data only.
- web/public/src/conformance.test.mjs: passes on the fixture, nine mutations each fail their rule (test written first, red, then green).
- web/public/package.json: `exports` for `./conformance` and `./fixture-port`.
- web/public/README.md: suite section and harness shape.
- docs/PLAN.md: WEB-057 done.

## Decisions
- Interpretation: "keyed on (ref, nonce)" means a new link (new nonce) for the same accept ref is not `used`. Flagged in the PR for the WEB-061 gateway review to confirm.

## Tokens or cost
Unknown.

## Next step
WEB-056 (per-purpose signing keys) stacked on this branch; WEB-061 runs this suite against the gateway adapter (partner lane handoff).
