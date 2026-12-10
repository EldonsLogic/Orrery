# Runbook: public pages flood limit (WAF rule, optional shared store)

Status: draft (WEB-055 code half), not run yet: no host project, WAF rule or store exists ([web/public README](../../web/public/README.md), needs before go-live)
Owner: eldon

## Purpose
The public pages (`/pay`, `/accept`, `/unsubscribe`, `/store`) limit requests in [ratelimit.mjs](../../web/public/src/ratelimit.mjs). The default store is per-instance memory, so it only slows abuse on one instance. Before any real pay, unsubscribe or accept link is sent:
1. **A platform WAF rate rule on the `web/public` project is the flood control (first choice, enough on its own):** it stops a flood before a function runs or a store is called.
2. **A shared store can be added to it:** [sharedstore.mjs](../../web/public/src/sharedstore.mjs), a Redis-compatible REST pipeline endpoint reached with `fetch`, so the package still has no dependencies. It makes the code limits hold across instances. The wire format is UNVERIFIED against a live store, and the provider and region are a founder decision.

The shared store is used together with the platform rule, never as the only flood control: every request to the four routes costs one or two store calls (bad tokens and storefront views included), and a store fault closes pay, accept and storefront for everyone.

## Failure modes (fixed in code, tested in `web/public/src/sharedstore.test.mjs`)
| Store state | pay, accept, storefront | unsubscribe |
|---|---|---|
| Throws, times out (300 ms in the handler, 250 ms per request in the adapter) or returns a count that is not a whole number | 503 | Fails open: a valid link answers 200, a bad token 400 |
| `PUBLIC_RATE_LIMIT_STORE_*` partly set or invalid | 503 (a store that always fails, never a fallback to memory) | Fails open |
| None of the three variables set | Per-instance memory (go-live still needs the WAF rule) | Same |

## Preconditions
- Access to the host's environment settings and firewall for the `web/public` project. Store credentials live only there, never in the repo, a log, a ticket or chat.

## Steps
### WAF rule (required)
1. On the host firewall for the `web/public` project, add a rate rule keyed on client IP, action 429, on paths `/pay/`, `/accept/` and `/store/`. It is a flood threshold set well above the code limits in `LIMITS`, not a copy of them: the 20 per minute limits are per ref, not per address, `/store/` is already 120 per minute per address in code, and many people can share one address.
2. Give `/unsubscribe/` its own rule with a much higher threshold, or leave it out. The code never refuses an unsubscribe by address, because mail scanners and carrier networks put many people behind one address, and a platform 429 would block a real opt-out before our code runs. With a shared store, prefer the much higher threshold: a path left out has no ceiling on the store calls it causes.
3. The figures are a founder decision. Exact rule syntax: UNVERIFIED until the host project exists.
4. Record the rules (paths, threshold, window, action) in a session log.

### Shared store (optional, only with the WAF rule)
1. Create the store in the approved region (founder decision) with a REST endpoint and token:
   - Eviction off (when full it refuses writes instead of dropping keys): a store that evicts live counters weakens the limit without any error.
   - Quota (requests and memory) sized for the WAF rule's ceiling, at up to two store calls per request. A used-up quota is a store fault, so pay, accept and storefront answer 503.
2. Set three host environment variables:
   - `PUBLIC_RATE_LIMIT_STORE_URL`: https, no credentials in it.
   - `PUBLIC_RATE_LIMIT_STORE_TOKEN`
   - `PUBLIC_RATE_LIMIT_KEY_SECRET`: 32 random bytes as base64url (at least 43 characters), used for nothing else. The code refuses one that equals the store token or any link signing secret. Generate it with `node -e "console.log(require('node:crypto').randomBytes(32).toString('base64url'))"`.
   Keys leave the function only as an HMAC under this secret, so the store never holds a client address or a ref. Rotating the secret resets the counters, which is harmless because windows last 60 seconds.
3. Redeploy.

### Either way
1. Make the public domain DNS only (not proxied), or configure the trusted proxy header. Behind a proxy every visitor shares a few buckets (UNVERIFIED on the host).
2. Add host log alerts on these error events. Each alert fires on one occurrence, because the code logs each event at most once a minute per instance, so a count threshold would hide a real fault:
   - `public_pages_client_address_missing`: the platform client-address header is missing in production.
   - `public_pages_rate_limit_store_error`: the store failed, timed out or answered badly.
   - `public_pages_rate_limit_store_misconfigured`: the store variables are partly set or invalid, or the key secret reuses the token or a link secret.

   No event carries the raw error.

## Verification (the row's acceptance; needs a preview deploy)
- Send more than the WAF threshold from one address within a minute: the rule answers 429.
- With a shared store, send more than 20 requests of one kind (GET or POST) for one synthetic pay link within a minute: the response is 429.
- With the store down or unreachable (for example a wrong token on the preview only), a valid synthetic unsubscribe link still answers 200 to POST, and a pay link answers 503.
- The store-error alert fires.

## Rollback
To remove the shared store, unset all three variables and redeploy. This returns to per-instance memory, which is acceptable only while no real link is sent or the WAF rule is in place. To remove the WAF rule, disable it in the host firewall; do that only while no real link is sent.

## Who
Eldon runs it; the partner confirms Verification before the first real link is sent.
