# web/public

Status: skeleton (WEB-048), not deployed
Owner: eldon

Public, tokenised pages for people who are not signed in: pay links, unsubscribe, click-to-accept and the storefront shell. It is a separate project from [../app](../app/README.md) with its own deploy config, so a fault or attack here cannot reach the app.

Decision source: [ADR-0076](../../docs/decisions/ADR-0076-phase-1-module-scope.md). Engine stays invisible ([ADR-0016](../../docs/decisions/ADR-0016-engine-invisibility.md)).

## What it is
- One dependency-free request handler (`src/handler.mjs`, Web `Request` in, `Response` out) served by `api/index.mjs`. Plain HTML, no scripts, no cookies.
- Routes: `/pay/:token`, `/unsubscribe/:token`, `/accept/:token` (GET shows a confirm page and never acts; POST acts, so link scanners cannot unsubscribe or accept anyone), `/store/:slug`.
- `src/tokens.mjs`: HMAC-signed links with expiry per purpose, a separate key set per purpose (WEB-056) with rotation, a nonce for single use. A token carries only an opaque ref. It proves we issued the link and grants nothing else.
- `src/ratelimit.mjs`: async, injectable limiter. A verified token is limited per ref (never per address, so shared addresses cannot block a person); page views (GET, HEAD) and actions (POST) have separate budgets, so link previews and scanners cannot use up the first payment, opt-out or acceptance; failed token checks count against the address, and once an address has 10 failures a minute pay and accept refuse it before verifying (that is what slows guessing). Unsubscribe is never refused by address and fails open if the store is down.
- Every string is in `messages/{ar,en}.json` (Arabic default, RTL). Styles use only `docs/brand/tokens` (copied by `scripts/copy-tokens.mjs`, git-ignored) and logical CSS properties.
- Own `vercel.json`: output `static/`, rewrite to `/api/index`, noindex, Referrer-Policy same-origin (not no-referrer: that makes browsers send `Origin: null` on form POSTs).

## What it does not do
No tenant lookup, no auth, no engine call. All of that sits behind the `port` object the gateway adapter passes in (contract in `src/handler.mjs`). Until a port and keys exist every route answers 503 (fail closed); this package holds two ports: the client of the gateway adapter ([wire rules](#gateway-wire-rules-web-061)) and the [synthetic preview adapter](#synthetic-preview-adapter-web-059), which never runs in production. The port contract: for `unsubscribe` and `accept`, a second call with the same `(ref, nonce)` must return `used`; `payStart` is the exception: it is idempotent until the invoice is paid and returns `used` only once it is paid (409, "already paid"), never while a payment is in progress (a payer who pressed Back must be able to resume, so an unfinished checkout returns `ok`). A submitted payment that the provider is still confirming returns `pending` (409 with `Retry-After`, "being processed, try again shortly"). Until a port enforces this, an unexpired link can be replayed. Single-use enforcement and "which tenant owns this ref" are the port's job and need a Tier 3 review when written.

## Run the tests (offline, synthetic data)
```
node --test web/public/src/*.test.mjs
```

## Needs before go-live (ADR-0018; nothing here is created yet)
1. A Vercel project for `web/public` (root directory `web/public`, separate from the app project).
2. `PUBLIC_PAY_HOSTS` (comma list of payment-provider hosts the pay redirect may use; empty refuses all) and the `PUBLIC_LINK_KEYS` environment variable: JSON with one key set per purpose, `{"pay":{"active":"p1","secrets":{"p1":"…"}},"accept":{…},"unsubscribe":{…}}`, set in the host dashboard, never committed ([key runbook](../../docs/runbooks/public-link-keys.md)).
3. Flood limit (WEB-055, code done; setup per the [flood-limit runbook](../../docs/runbooks/public-rate-limit.md)): a platform WAF rate rule on this project, with `/unsubscribe/` left out or given a much higher threshold; the shared store in `src/sharedstore.mjs` can be added to it, never replaces it (set `PUBLIC_RATE_LIMIT_STORE_URL`, `PUBLIC_RATE_LIMIT_STORE_TOKEN`, `PUBLIC_RATE_LIMIT_KEY_SECRET`; keys leave the function only as an HMAC); the in-memory default only limits one instance. A store error, timeout or bad count fails pay, accept and storefront closed (503); unsubscribe fails open; a partly set store config fails closed, never falls back to memory. The domain must be DNS only (not proxied), or the trusted proxy header must be configured: behind a proxy every visitor shares a few buckets (UNVERIFIED on the platform). A missing client-address header in production shares one strict bucket (no higher limit) and logs `public_pages_client_address_missing` at error level at most once a minute per instance; store faults log `public_pages_rate_limit_store_error`. Owed: the WAF rule (and the store if chosen), the host alerts on those events (each firing on one occurrence), and the preview acceptance run.
4. The gateway port adapter (pay start, unsubscribe, accept, storefront lookup) with its tenancy review (WEB-061), passing the port conformance suite (WEB-057, below) unchanged. The client half is built (`src/gateway-port.mjs`, [wire rules](#gateway-wire-rules-web-061) below); the gateway half and a live gateway address are owed, so production answers 503. Then set `PUBLIC_GATEWAY_URL` (an https origin), `PUBLIC_GATEWAY_KEY_ID` and `PUBLIC_GATEWAY_SECRET` in the host dashboard, the values of production for the Production environment only, and host alerts on `public_pages_gateway_port_misconfigured`, `public_pages_gateway_fault`, `public_pages_unsubscribe_unknown` and `public_pages_pay_redirect_refused`.
5. Log redaction for `/pay/`, `/unsubscribe/` and `/accept/` paths on the host (tokens sit in the URL). UNVERIFIED whether the host can redact paths in its logs and drains; if not, host log access is access to live pay and accept links for 14 days (WEB-059).
6. The public domain and DNS for these pages.
7. Separate signing keys per purpose (WEB-056, done in code): pay, accept and unsubscribe each have their own key set; a key verifies only its own purpose, the accept set also makes the accept confirmation proofs, and one secret in two purposes or a missing set fails closed (503). Pay and accept rotate with a 14-day overlap; unsubscribe keys stay loaded for the ten-year link life. Generating, loading, rotating and leak response: [key runbook](../../docs/runbooks/public-link-keys.md). Owed at go-live: real keys generated and loaded per the runbook.
8. A preview deploy wired to the [synthetic preview adapter](#synthetic-preview-adapter-web-059) (adapter built; the deploy and every check here are owed) proving, as separately named setups (WEB-059): with keys but no port a valid link answers 503; with keys set `/unsubscribe/x` answers 400 (a bad token); with no keys any token route answers 503; with the synthetic adapter valid pay, unsubscribe and accept links complete. Also: the function bundle has `messages/**` (`vercel.json` `includeFiles`); a browser form POST works in Chrome, Safari and Firefox; HSTS is present (UNVERIFIED); contrast in light and dark; the function region: `vercel.json` pins `fra1` (Frankfurt) as a proposed value, not an approved one (no region policy for this project is approved yet, and Vercel lists no Gulf or Egypt region: https://vercel.com/docs/regions, accessed 2026-12-09), so a founder confirms or changes it before go-live. If the function sees an internal host or `http:`, the Origin check moves to a configured origin.
9. Legal review of the accept page (WEB-058) before any real accept link is sent.

## Synthetic preview adapter (WEB-059)
`src/preview.mjs` is the fixture port behind a gate, so a preview deploy can complete links before the gateway adapter exists. It is on only when all of these hold; otherwise there is no port (503), and a refused opt-in logs `public_pages_preview_adapter_refused`:
- `VERCEL_ENV` and `VERCEL_TARGET_ENV` are both exactly `preview` (a missing one is refused, and so is a custom environment);
- `PUBLIC_PREVIEW_ADAPTER` is exactly `synthetic` (leave it unset to record the "keys but no port" setup);
- the handler is not running as production (it drops a synthetic port again). This reads the same `VERCEL_ENV`, so it guards against wiring the adapter wrongly, not against a wrong `VERCEL_ENV`.

The gate is made of environment values, so these setup rules are part of the control (UNVERIFIED whether a project variable can override `VERCEL_ENV` or `VERCEL_TARGET_ENV`):
- never define a variable whose name starts with `VERCEL_`, in any environment;
- set `PUBLIC_PREVIEW_ADAPTER` on the Preview environment only;
- keep the host's deployment protection on for previews, and do not assign a custom domain to a branch that has the opt-in (it still counts as a preview: https://vercel.com/docs/deployments/environments, accessed 2026-12-09).

A ref outside `synthetic_` gets 503. The adapter's state is in memory per instance, so a used link can work again after a cold start or on another instance.

Owed checks on the real project: both `VERCEL_ENV` and `VERCEL_TARGET_ENV` are present on a preview (if the host does not set the target, the adapter stays off; bring that evidence back rather than loosening the gate); a project variable named `VERCEL_ENV` cannot change what the function sees; a preview promoted to production does not serve the adapter. Before go-live: the Production environment has no `PUBLIC_PREVIEW_ADAPTER` and no hand-made `VERCEL_*` variable.

Turn on "Enable access to System Environment Variables" for the project (without it we expect `VERCEL_ENV` to be unset and the adapter to stay off; UNVERIFIED, implied but not stated by https://vercel.com/docs/environment-variables/system-environment-variables, accessed 2026-12-09). Preview environment variables: `PUBLIC_PREVIEW_ADAPTER=synthetic`, `PUBLIC_PAY_HOSTS=example.com` (the synthetic checkout redirects to `https://<first host>/synthetic-checkout`) and a `PUBLIC_LINK_KEYS` made for preview only, never the production keys. No route issues links. Make them locally from the repo root with the preview keys in your shell, then append each path to the preview URL:
```
node --input-type=module -e "import { SYNTHETIC_REFS } from './web/public/src/preview.mjs'; import { signToken } from './web/public/src/tokens.mjs'; const keys = JSON.parse(process.env.PUBLIC_LINK_KEYS); for (const [purpose, ref] of Object.entries(SYNTHETIC_REFS)) console.log('/' + purpose + '/' + signToken(keys, { purpose, ref, ttlSeconds: 3600 }));"
```

## Port contract additions (review round 1)
- `acceptDocument(ref) -> { title, version } | null`: the page shows the title and version; `version` is an immutable revision id (a changed text is a new id, never an edit). The page also issues a MAC confirmation over (ref, nonce, revision) and the POST is refused (400) before the port unless the posted revision carries it, so a version nobody was shown cannot be recorded.
- `accept(ref, nonce, { at, docVersion, locale, kid })`: the port records time, document version, locale and `kid` (the id of the key that signed the link, so a leak review can list acceptances made under a leaked key, ADR-0119), and returns `stale` if `docVersion` is no longer current (page answers 409). Single use is keyed on (ref, nonce), never on the token string.
- Unsubscribe links last up to ten years; revocation (refusing a ref) is the port's job, not expiry.
- Pay routes add the hosts in `PUBLIC_PAY_HOSTS` (exact hostnames, https) to CSP `form-action`, because Chrome applies it to the 303 target. UNVERIFIED in a real browser until a preview exists (ADR-0018).
- Rate limit: IPv6 clients are keyed on their /64; a full store evicts the oldest entries instead of refusing new clients.
- Review round 2 (line-by-line): `payStart` must be idempotent until the invoice is paid (a repeat call returns the same or a fresh provider session); `used` means already paid and the page says so plainly, never "not valid". Unsubscribe `unknown` shows the done page, so the port must log or alert on it. The redirect sends the parsed URL, https only, default port only, exact allow-listed host. Never key single use, dedupe or log matching on the token string; key on (ref, nonce).
- Stylesheets are requested with `referrerpolicy="no-referrer"`, so the token path never travels in a Referer, even same-origin. Host log redaction should still cover the Referer field (WEB-059). The Latin brand name is wrapped in `<bdi>` (headings) or first-strong isolates (titles) in Arabic pages (ADR-0066).

## Gateway wire rules (WEB-061)
`src/gateway-port.mjs` is the port of `src/handler.mjs` as signed HTTPS calls; the gateway adapter implements the other side of these rules. Why it is built this way, and what the gateway checks itself: [ADR-0189](../../docs/decisions/ADR-0189-signed-calls-from-the-public-pages-to-the-gateway.md) (Proposed). `src/gateway-port.vectors.json` holds test vectors (synthetic secret) that both sides test against.

**Request.** `POST <origin>/public-links/v1/<operation>`, JSON in UTF-8, no query string (the gateway refuses one). The ref travels in the body, so an address in a log names no link. The gateway refuses a missing, extra or repeated field (a tenant field included) and a body over 2 KiB.

| Operation | Request fields | `status` answers | Fields added on `ok` |
|---|---|---|---|
| `pay-start` | `ref`, `nonce` | `ok`, `used`, `pending`, `unknown` | `redirect_url` (https, at most 2048 characters) |
| `unsubscribe` | `ref`, `nonce` | `ok`, `used`, `unknown` | none |
| `accept-document` | `ref` | `ok`, `unknown` | `title` (1 to 300 characters, UTF-16 units), `version` (1 to 128 characters, UTF-16 units) |
| `accept` | `ref`, `nonce`, `at`, `doc_version`, `locale` (`ar` or `en`), `link_kid` (string or `null`) | `ok`, `used`, `unknown`, `stale` | none |
| `storefront` | `slug` | `ok`, `unknown` | `slug` (the one asked for) |

Formats, all strings: `ref` 8 to 64 and `nonce` exactly 12 of `A-Z a-z 0-9 _ -`; `slug` 1 to 48 of `a-z 0-9 -`; `link_kid` as a key id below; `at` in UTC with milliseconds. Whoever issues a link makes its ref of at least 22 random base64url characters (128 bits); the shortest length allowed here is for test refs. `title` and `version` hold no control character, no half of a surrogate pair and no replacement character (U+FFFD, the mark of a damaged text), and `title` none of U+202A to U+202E and U+2066 to U+2069, which turn the reading direction around (U+200E and U+200F are fine). Check these when a document is stored: the page answers 503 for anything else.

`at` is the page's clock (`2030-01-01T00:00:00.000Z`); the gateway stores it as given beside its own time and never judges a request by it. `link_kid` is `null` only from the conformance suite; the page always sends the id. Lengths are UTF-16 units.

**Signature.** Four headers: `x-seshna-key-id` (1 to 16 of `A-Z a-z 0-9 _ -`), `x-seshna-time` (Unix seconds), `x-seshna-request-id` (22 base64url characters, 128 random bits, new for every call) and `x-seshna-signature`: `v1=` plus the base64url (no padding) HMAC-SHA256 of these seven lines, joined by one line feed with none at the end:
```
seshna-public-port-v1
<x-seshna-key-id>
POST
/public-links/v1/<operation>
<x-seshna-time>
<x-seshna-request-id>
<SHA-256 of the body bytes, lowercase hex>
```
The HMAC key is the secret's own characters, not their base64url decoding. The gateway, in this order:
1. refuses an unknown key id, a time that is not plain digits, and a time more than 60 seconds from its clock either way;
2. hashes the bytes it received, before parsing them, builds the text from the header values and path as received, and compares in constant time;
3. only then stores the request id, in one atomic step that refuses an id it already has. Ids are shared by all instances, kept at least 180 seconds (the window is 120), and kept when the call then fails;
4. parses the body and looks the link up in its own list of issued links: a ref that was never issued, a `nonce` that was not issued with this ref, another purpose, an expired or a withdrawn link all get `unknown`, in the same transaction as the effect ([ADR-0189](../../docs/decisions/ADR-0189-signed-calls-from-the-public-pages-to-the-gateway.md), choice b). `accept-document` carries no nonce, so there the ref alone is looked up. No real link is sent before this check and the part that issues links are in.

The secret is made like a link key, belongs to one environment, and is never a link key or a rate-limit secret. The key id is the environment's name (1 to 12 of `a-z 0-9`), a hyphen and a number without a zero in front, for example `prod-1` or `staging-3`; every production environment has a name that starts with `prod`, and no other environment does. The page refuses a secret with fewer than 16 different characters and the published secret of the test vectors. To rotate it: add the new key id at the gateway, switch the page, then remove the old one. After a leak: remove the old one at once; the pages answer 503 until the page has the new one.

**Answer.** Status 200 with `content-type: application/json` and exactly `request_id` (the one sent), `status` and the fields in the table, at most 8 KiB. `unknown` means the gateway looked and refuses this link; every other failure (bad signature, bad request, store or backend down) is a status other than 200, whose body the page never reads. Answers are not signed: the page relies on TLS and on the repeated request id, and holds a payment address to `PUBLIC_PAY_HOSTS`. An unsubscribe the gateway answers with `unknown` must raise an alert there too, naming the ref, because the visitor sees "done".

**The page's side.** Any other status code, status word, field or request id, a repeated field, bytes that are not UTF-8, a redirect, or no complete answer within 5 seconds throws, and the visitor gets 503. The page never retries by itself. A call that timed out may have taken effect, so the visitor's next try can answer `used`.

**What the page logs**, at error level, one line per event. No token, link, ref, nonce, secret, signature, answer or error text is ever in it:
- `public_pages_gateway_fault reason=<code> operation=<operation> request_id=<id>`: a call that ended in 503. The gateway logs the same request id, so both sides can be matched. Codes: `status_<number>` (401: secret, key id or clock), `timeout`, `no_answer` (name, connection, TLS or a redirect), `not_json`, `unreadable_answer` (too large or cut off), `bad_answer`, `bad_argument` (refused before sending, request id `none`) and `internal`.
- `public_pages_unsubscribe_unknown request_id=<id>`: an opt-out the gateway did not know.
- `public_pages_pay_redirect_refused`: a payment address outside `PUBLIC_PAY_HOSTS` (at most once a minute per instance).

**Switched on by** the three `PUBLIC_GATEWAY_*` variables. None set: no port. The address is an https origin, with a port if needed, and names a host (a bare IP address or `localhost` is refused). Partly set, malformed, a reused secret, or a `PUBLIC_LINK_KEYS` that cannot be read (reuse could not be ruled out): no port and the event `public_pages_gateway_port_misconfigured`. A deploy with `PUBLIC_PREVIEW_ADAPTER` set never uses the gateway.

**Production only.** Set the production values for the host's Production environment only, never for "all environments": a preview runs the code of a branch, and that code could read them. As a second guard the page checks that the key fits the deploy. A key id that starts with `prod` works only where `VERCEL_ENV` is exactly `production`, any other key id only where it is exactly `preview` (a staging deploy is a preview or a custom environment; UNVERIFIED that a custom environment reports `preview` there). A deploy that says neither gets no key at all. A refused deploy has no port, so it answers 503 as when the gateway is down, and logs `public_pages_gateway_port_misconfigured setting=<name>` once per start: `PUBLIC_GATEWAY_KEY_ID` when the key is one of another environment, `VERCEL_ENV` when the deploy does not say what it is (see the system variables in [the preview section](#synthetic-preview-adapter-web-059)). The guard stops the calls; it does not take the secret away from the preview, so remove the value there and change the key.

## Port conformance suite (WEB-057)
`src/conformance.mjs` (package export `./conformance`) checks any port against the rules above: revoked refs refused by every operation, before and after a successful or stale call, on the same link and a new one, and a refused accept records nothing; a ref the port never had, or a ref of another kind, refused by every operation without changing that ref's real record (fail closed); single use keyed on (ref, nonce) (a repeat is `used`; the same nonce on another ref, or a new link for the same accept ref, is not, and keeps its own record), also under concurrent calls (exactly one `ok`); `payStart` idempotent until paid and `used` only when paid, including an invoice paid after its checkout started (`pending` for a payment still being confirmed), and each redirect leads to the checkout of its own invoice; unsubscribe `ok` really opts the contact out and `unknown` changes nothing; unsubscribe `unknown` is logged or alerted, for a ref never seen and for a revoked one; `accept` refuses a stale revision without using up the link, and records the revision, time and locale it was given; `storefront` answers a known slug and returns `null` for an unknown one. `runConformance(createHarness)` runs each check on a fresh harness and returns `[{ id, rule, ok, message }]`; it never throws. `assertConformance(createHarness)` throws one error naming every failed check: WEB-061 calls this one, so a caller cannot pass by not reading the results. `CHECKS` is frozen to the leaves.

A harness is `{ port, seed, alerts, acceptance, subscribed, checkout }` (shape documented in `src/fixture-port.mjs`) and must be over a fresh store per check (checks reuse the same synthetic refs for different kinds): `seed` creates synthetic invoices (`open`, `checkout`, `pending`, `paid`), contacts, document revisions and storefronts and revokes refs (seeding a ref again replaces its state, and seed calls may be async); `alerts()` returns what the port logged or alerted; `acceptance(ref, nonce)` returns the stored record; `subscribed(ref)` says whether the contact still receives mail; `checkout(redirectUrl)` names the invoice ref the provider session is for. `src/fixture-port.mjs` (export `./fixture-port`) is the in-memory reference port; `src/conformance.test.mjs` shows it passes and that a mutated fixture fails each rule. The gateway adapter (WEB-061) supplies its own harness over a synthetic test tenant and must pass unchanged. The port never receives the token string, so nothing it keys on can be the token.

What passing does not prove (WEB-061 review covers these):
- Tenancy: the harness has one namespace, so the suite says nothing about which tenant owns a ref or whether one tenant's ref is refused under another. That is the WEB-061 Tier 3 tenancy review.
- The pay redirect host: the suite only requires `https://`; the handler applies the full rule (allow-listed host, default port, no user info) and refuses anything else with 503, so a wrong host is an outage, not a leak.
- A second accept link for the same ref (new nonce) must answer `ok` with its own record, as the contract reads today; what an acceptance starts runs once per document version, whichever link it came by (Q-844, answered 2026-12-30). The suite cannot observe that; the gateway's store marks the one acceptance that starts things ([ADR-0190](../../docs/decisions/ADR-0190-the-store-behind-the-public-links.md) point 4).
