# Session log: web-048-line-by-line-560

Date: 2026-12-06
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: WEB-048,WEB-055,WEB-056,WEB-057,WEB-058,WEB-059

## Summary
Eldon's line-by-line round on PR #560 (29 items, Recommended option recorded per item; items 13 refined, 14 B, 20 A plus B, 21 B changed by an independent security read). Fixed in web/public: verify-first per-ref rate limits with the invalid bucket now refusing pay and accept before verifying, async limiter (store errors fail closed, unsubscribe fails open), missing-address log, parsed-URL pay redirect on the default port only, one validated pay host list, plain `used` messages for pay and accept, unsubscribe `unknown` shown as done, own-property purpose check, canonical token string, `typeof` ref check, `role` attributes, `includeFiles`. Follow-ups rowed: WEB-055 to WEB-059 (shared store or WAF gate, per-purpose keys, port conformance, accept legal review, preview verification and log redaction). Tests 50 pass.

## Files touched
- web/public/src/{handler,ratelimit,tokens,render}.mjs, messages/{ar,en}.json, vercel.json, api/index.mjs, README.md and the tests
- docs/PLAN.md: rows WEB-055 to WEB-059
- docs/log: this file

## Decisions
- None new. Unsubscribe is never refused by address or by our own limiter failing; a verified token is limited per ref. No `PUBLIC_ORIGIN` (url.origin kept).

## Tokens or cost
Unknown or approximate, if known.

## Next step
Row WEB-048 stays `doing`; WEB-055 to WEB-059 are todo. Not fixed in code on purpose: per-purpose keys (WEB-056), log redaction and HSTS (UNVERIFIED, WEB-059).
