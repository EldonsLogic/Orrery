# web/public

Status: skeleton (WEB-048), not deployed
Owner: eldon

Public, tokenised pages for people who are not signed in: pay links, unsubscribe, click-to-accept and the storefront shell. It is a separate project from [../app](../app/README.md) with its own deploy config, so a fault or attack here cannot reach the app.

Decision source: [ADR-0076](../../docs/decisions/ADR-0076-phase-1-module-scope.md). Engine stays invisible ([ADR-0016](../../docs/decisions/ADR-0016-engine-invisibility.md)).

## What it is
- One dependency-free request handler (`src/handler.mjs`, Web `Request` in, `Response` out) served by `api/index.mjs`. Plain HTML, no scripts, no cookies.
- Routes: `/pay/:token`, `/unsubscribe/:token`, `/accept/:token` (GET shows a confirm page and never acts; POST acts, so link scanners cannot unsubscribe or accept anyone), `/store/:slug`.
- `src/tokens.mjs`: HMAC-signed links with expiry per purpose, key rotation, a nonce for single use. A token carries only an opaque ref. It proves we issued the link and grants nothing else.
- `src/ratelimit.mjs`: async, injectable limiter. A verified token is limited per ref (never per address, so shared addresses cannot block a person); page views (GET, HEAD) and actions (POST) have separate budgets, so link previews and scanners cannot use up the first payment, opt-out or acceptance; failed token checks count against the address, and once an address has 10 failures a minute pay and accept refuse it before verifying (that is what slows guessing). Unsubscribe is never refused by address and fails open if the store is down.
- Every string is in `messages/{ar,en}.json` (Arabic default, RTL). Styles use only `docs/brand/tokens` (copied by `scripts/copy-tokens.mjs`, git-ignored) and logical CSS properties.
- Own `vercel.json`: output `static/`, rewrite to `/api/index`, noindex, Referrer-Policy same-origin (not no-referrer: that makes browsers send `Origin: null` on form POSTs).

## What it does not do
No tenant lookup, no auth, no engine call. All of that sits behind the `port` object the gateway adapter passes in (contract in `src/handler.mjs`). Until a port and keys exist every route answers 503 (fail closed). The port contract: for `unsubscribe` and `accept`, a second call with the same `(ref, nonce)` must return `used`; `payStart` is the exception: it is idempotent until the invoice is paid and returns `used` only once it is paid (409, "already paid"), never while a payment is in progress (a payer who pressed Back must be able to resume, so an unfinished checkout returns `ok`). A submitted payment that the provider is still confirming returns `pending` (409 with `Retry-After`, "being processed, try again shortly"). Until a port enforces this, an unexpired link can be replayed. Single-use enforcement and "which tenant owns this ref" are the port's job and need a Tier 3 review when written.

## Run the tests (offline, synthetic data)
```
node --test web/public/src/*.test.mjs
```

## Needs before go-live (ADR-0018; nothing here is created yet)
1. A Vercel project for `web/public` (root directory `web/public`, separate from the app project).
2. `PUBLIC_PAY_HOSTS` (comma list of payment-provider hosts the pay redirect may use; empty refuses all) and the `PUBLIC_LINK_KEYS` environment variable: JSON `{"active":"k1","secrets":{"k1":"<32+ random chars>"}}`, set in the host dashboard, never committed.
3. Flood limit (WEB-055): a platform WAF rate rule on this project (first choice) or a shared store behind the async store interface; the in-memory default only limits one instance. Pay, accept and storefront fail closed if the store fails, unsubscribe fails open. The domain must be DNS only (not proxied), or the trusted proxy header must be configured: behind a proxy every visitor shares a few buckets (UNVERIFIED on the platform). A missing client-address header in production is logged once per instance and shares one strict bucket (no higher limit).
4. The gateway port adapter (pay start, unsubscribe, accept, storefront lookup) with its tenancy review (WEB-061), passing the port conformance suite (WEB-057, below) unchanged.
5. Log redaction for `/pay/`, `/unsubscribe/` and `/accept/` paths on the host (tokens sit in the URL). UNVERIFIED whether the host can redact paths in its logs and drains; if not, host log access is access to live pay and accept links for 14 days (WEB-059).
6. The public domain and DNS for these pages.
7. Separate signing keys per purpose (WEB-056): one key set signs all three purposes today, and ten-year unsubscribe links keep every secret loaded. Key runbook: 32 or more random bytes from a CSPRNG.
8. A preview deploy wired to a synthetic preview adapter (preview only, never production or real data) proving, as separately named setups (WEB-059): with keys but no port a valid link answers 503; with keys set `/unsubscribe/x` answers 400 (a bad token); with no keys any token route answers 503; with the synthetic adapter valid pay, unsubscribe and accept links complete. Also: the function bundle has `messages/**` (`vercel.json` `includeFiles`); a browser form POST works in Chrome, Safari and Firefox; HSTS is present (UNVERIFIED); contrast in light and dark; `regions` set per the approved region policy. If the function sees an internal host or `http:`, the Origin check moves to a configured origin.
9. Legal review of the accept page (WEB-058) before any real accept link is sent.

## Port contract additions (review round 1)
- `acceptDocument(ref) -> { title, version } | null`: the page shows the title and version; `version` is an immutable revision id (a changed text is a new id, never an edit). The page also issues a MAC confirmation over (ref, nonce, revision) and the POST is refused (400) before the port unless the posted revision carries it, so a version nobody was shown cannot be recorded.
- `accept(ref, nonce, { at, docVersion, locale })`: the port records time, document version and locale, and returns `stale` if `docVersion` is no longer current (page answers 409). Single use is keyed on (ref, nonce), never on the token string.
- Unsubscribe links last up to ten years; revocation (refusing a ref) is the port's job, not expiry.
- Pay routes add the hosts in `PUBLIC_PAY_HOSTS` (exact hostnames, https) to CSP `form-action`, because Chrome applies it to the 303 target. UNVERIFIED in a real browser until a preview exists (ADR-0018).
- Rate limit: IPv6 clients are keyed on their /64; a full store evicts the oldest entries instead of refusing new clients.
- Review round 2 (line-by-line): `payStart` must be idempotent until the invoice is paid (a repeat call returns the same or a fresh provider session); `used` means already paid and the page says so plainly, never "not valid". Unsubscribe `unknown` shows the done page, so the port must log or alert on it. The redirect sends the parsed URL, https only, default port only, exact allow-listed host. Never key single use, dedupe or log matching on the token string; key on (ref, nonce).
- Stylesheets are requested with `referrerpolicy="no-referrer"`, so the token path never travels in a Referer, even same-origin. Host log redaction should still cover the Referer field (WEB-059). The Latin brand name is wrapped in `<bdi>` (headings) or first-strong isolates (titles) in Arabic pages (ADR-0066).

## Port conformance suite (WEB-057)
`src/conformance.mjs` (package export `./conformance`) checks any port against the rules above: revoked refs refused by every operation, before and after a successful or stale call, on the same link and a new one, and a refused accept records nothing; a ref the port never had, or a ref of another kind, refused by every operation without changing that ref's real record (fail closed); single use keyed on (ref, nonce) (a repeat is `used`; the same nonce on another ref, or a new link for the same accept ref, is not, and keeps its own record), also under concurrent calls (exactly one `ok`); `payStart` idempotent until paid and `used` only when paid, including an invoice paid after its checkout started (`pending` for a payment still being confirmed), and each redirect leads to the checkout of its own invoice; unsubscribe `ok` really opts the contact out and `unknown` changes nothing; unsubscribe `unknown` is logged or alerted, for a ref never seen and for a revoked one; `accept` refuses a stale revision without using up the link, and records the revision, time and locale it was given; `storefront` answers a known slug and returns `null` for an unknown one. `runConformance(createHarness)` runs each check on a fresh harness and returns `[{ id, rule, ok, message }]`; it never throws. `assertConformance(createHarness)` throws one error naming every failed check: WEB-061 calls this one, so a caller cannot pass by not reading the results. `CHECKS` is frozen to the leaves.

A harness is `{ port, seed, alerts, acceptance, subscribed, checkout }` (shape documented in `src/fixture-port.mjs`) and must be over a fresh store per check (checks reuse the same synthetic refs for different kinds): `seed` creates synthetic invoices (`open`, `checkout`, `pending`, `paid`), contacts, document revisions and storefronts and revokes refs (seeding a ref again replaces its state, and seed calls may be async); `alerts()` returns what the port logged or alerted; `acceptance(ref, nonce)` returns the stored record; `subscribed(ref)` says whether the contact still receives mail; `checkout(redirectUrl)` names the invoice ref the provider session is for. `src/fixture-port.mjs` (export `./fixture-port`) is the in-memory reference port; `src/conformance.test.mjs` shows it passes and that a mutated fixture fails each rule. The gateway adapter (WEB-061) supplies its own harness over a synthetic test tenant and must pass unchanged. The port never receives the token string, so nothing it keys on can be the token.

What passing does not prove (WEB-061 review covers these):
- Tenancy: the harness has one namespace, so the suite says nothing about which tenant owns a ref or whether one tenant's ref is refused under another. That is the WEB-061 Tier 3 tenancy review.
- The pay redirect host: the suite only requires `https://`; the handler applies the full rule (allow-listed host, default port, no user info) and refuses anything else with 503, so a wrong host is an outage, not a leak.
- A second accept link for the same ref (new nonce) must answer `ok` with its own record, as the contract reads today; whatever an acceptance triggers must therefore be idempotent per (ref, revision). The suite cannot observe that. Q-844 is open on whether to keep this.
