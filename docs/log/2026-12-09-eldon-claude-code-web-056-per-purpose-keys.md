# Session log: web-056-per-purpose-keys

Date: 2026-12-09
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: WEB-056

## Summary
Per-purpose signing keys for the public links (pay, accept, unsubscribe) with fail-closed key checks and a key runbook; stacked on the WEB-057 branch (PR #627). Tier 3: needs human line-by-line review before merge.

## Files touched
- web/public/src/tokens.mjs: `PUBLIC_LINK_KEYS` is now `{ pay, accept, unsubscribe }`, each `{ active, secrets }`; sign and verify use only the purpose's own set; accept confirmation proofs use the accept set; a missing set, a short secret, a missing active kid or one secret in two purposes throws (handler answers 503).
- web/public/src/tokens.test.mjs, handler.test.mjs: per-purpose fixtures; acceptance tests (pay rotation leaves old unsubscribe links valid, leaked pay key cannot sign unsubscribe or accept links or accept proofs, misconfiguration fails closed). Written first, red, then green.
- web/public/api/index.mjs, web/public/README.md: new key format, go-live item 7 updated.
- docs/runbooks/public-link-keys.md (new) and docs/runbooks/README.md: generation (32 random bytes, CSPRNG), routine rotation (14-day overlap for pay and accept, unsubscribe keys kept ten years), leak response, verification, rollback.
- docs/PLAN.md: WEB-056 done (merge still waits for the Tier 3 line-by-line review).

## Decisions
- No ADR: the key format is internal to web/public and not yet deployed, so no migration of the old single-set format; the old format is refused (fails closed).

## Tokens or cost
Unknown.

## Next step
Human line-by-line review of the WEB-056 PR. Follow-ups listed in its body (port records the accept key id for leak review; a softer page for an unsubscribe link whose key was removed).
