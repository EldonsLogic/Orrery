# Session log: web-048-public-pages

Date: 2026-12-06
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: WEB-048

## Summary
WEB-048 skeleton: `web/public`, a separate dependency-free project for pay, unsubscribe, click-to-accept and storefront shell pages, with signed expiring tokens, rate limits, no cookies and 31 offline tests. Row stays `doing`.

## Files touched
- web/public/**: handler, tokens, rate limit, i18n (ar, en), render, own vercel.json, tests, README
- docs/PLAN.md: WEB-048 todo to doing
- docs/log: this file

## Advisor (Opus, read-only)
- No critical defect. Fixed: client id from the platform-set header only, store size cap, pay redirect host allow-list, Sec-Fetch-Site check, nonce shape check, README go-live items (log redaction, replay contract).

## Decisions
- None new. Follows ADR-0076, ADR-0016, ADR-0018. Backend lookups are an injected port, so no auth or tenancy logic was written (that would be Tier 3).

## Tokens or cost
Unknown or approximate, if known.

## Next step
Row stays `doing` until: Vercel project, PUBLIC_LINK_KEYS, shared rate-limit store, gateway port adapter with tenancy review (Tier 3), domain. All listed in web/public/README.md. Checks run: web/public tests (31), web scripts tests (150), check_docs, check_repo_hygiene, check_plan_independence.

## Review round 1 fixes (Opus review of PR #560; fixed by a Sonnet session)
- 1 Lint: `public/**/*.mjs` globals block in web/eslint.config.mjs, `Buffer` imported. 2 CI: web.yml runs `node --test web/public/src/*.test.mjs`.
- 3 Origin: Referrer-Policy is now `same-origin` (header, meta, vercel.json); `Origin: null` and cross-site Sec-Fetch-Site stay refused. No per-form token: the signed link is already the capability and there are no cookies (advisor, Opus, agreed). Tests send a real form flow. UNVERIFIED in a real browser (no preview exists).
- 4 CSP: pay routes list only the configured provider hosts in `form-action`, no wildcard, tested. UNVERIFIED in Chrome.
- 5 Language link is query-only (`?lang=xx`). 6 Accept shows document title and version, posts the version, port records it and refuses stale ones (legal wording stays a Tier 3 or legal point). 7 Unsubscribe ttl up to ten years, decision here. 8 Rate limit: /64 keys, eviction instead of refusal.
- Decision: unsubscribe links do not expire in practice; revocation is the port's. Tests 39 pass; web lint, check_docs, check_repo_hygiene, check_plan_independence pass. `pnpm test` in web fails locally on Node 22 only (`node --test scripts` directory form); CI uses Node 20.
- Final advisor (Opus): no high defect; fixed batch eviction, chunked-body size limit, hex IPv4-mapped keys, lowercase pay hosts. Not fixed (low): token in Referer for same-site static CSS requests, NAT64 forms.
