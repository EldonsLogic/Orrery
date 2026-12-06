# web/public

Status: skeleton (WEB-048), not deployed
Owner: eldon

Public, tokenised pages for people who are not signed in: pay links, unsubscribe, click-to-accept and the storefront shell. It is a separate project from [../app](../app/README.md) with its own deploy config, so a fault or attack here cannot reach the app.

Decision source: [ADR-0076](../../docs/decisions/ADR-0076-phase-1-module-scope.md). Engine stays invisible ([ADR-0016](../../docs/decisions/ADR-0016-engine-invisibility.md)).

## What it is
- One dependency-free request handler (`src/handler.mjs`, Web `Request` in, `Response` out) served by `api/index.mjs`. Plain HTML, no scripts, no cookies.
- Routes: `/pay/:token`, `/unsubscribe/:token`, `/accept/:token` (GET shows a confirm page and never acts; POST acts, so link scanners cannot unsubscribe or accept anyone), `/store/:slug`.
- `src/tokens.mjs`: HMAC-signed links with expiry per purpose, key rotation, a nonce for single use. A token carries only an opaque ref. It proves we issued the link and grants nothing else.
- `src/ratelimit.mjs`: per-route limits plus a stricter limit on failed token checks.
- Every string is in `messages/{ar,en}.json` (Arabic default, RTL). Styles use only `docs/brand/tokens` (copied by `scripts/copy-tokens.mjs`, git-ignored) and logical CSS properties.
- Own `vercel.json`: output `static/`, rewrite to `/api/index`, noindex, Referrer-Policy same-origin (not no-referrer: that makes browsers send `Origin: null` on form POSTs).

## What it does not do
No tenant lookup, no auth, no engine call. All of that sits behind the `port` object the gateway adapter passes in (contract in `src/handler.mjs`). Until a port and keys exist every route answers 503 (fail closed). The port contract: a second call with the same `(ref, nonce)` must return `used`; until a port enforces it, an unexpired link can be replayed. Single-use enforcement and "which tenant owns this ref" are the port's job and need a Tier 3 review when written.

## Run the tests (offline, synthetic data)
```
node --test web/public/src/*.test.mjs
```

## Needs before go-live (ADR-0018; nothing here is created yet)
1. A Vercel project for `web/public` (root directory `web/public`, separate from the app project).
2. `PUBLIC_PAY_HOSTS` (comma list of payment-provider hosts the pay redirect may use; empty refuses all) and the `PUBLIC_LINK_KEYS` environment variable: JSON `{"active":"k1","secrets":{"k1":"<32+ random chars>"}}`, set in the host dashboard, never committed.
3. A shared rate-limit store (one counter across instances, for example a managed key-value store); the in-memory default only limits one instance.
4. The gateway port adapter (pay start, unsubscribe, accept, storefront lookup) and its tenancy review.
5. Log redaction for `/pay/`, `/unsubscribe/` and `/accept/` paths on the host (tokens sit in the URL).
6. The public domain and DNS for these pages.

## Port contract additions (review round 1)
- `acceptDocument(ref) -> { title, version } | null`: the page shows the title and version; the form posts the version back.
- `accept(ref, nonce, { at, docVersion, locale })`: the port records time, document version and locale, and returns `stale` if `docVersion` is no longer current (page answers 409). Single use is keyed on (ref, nonce), never on the token string.
- Unsubscribe links last up to ten years; revocation (refusing a ref) is the port's job, not expiry.
- Pay routes add the hosts in `PUBLIC_PAY_HOSTS` (exact hostnames, https) to CSP `form-action`, because Chrome applies it to the 303 target. UNVERIFIED in a real browser until a preview exists (ADR-0018).
- Rate limit: IPv6 clients are keyed on their /64; a full store evicts the oldest entries instead of refusing new clients.
