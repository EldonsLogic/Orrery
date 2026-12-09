# Runbook: public pages flood limit (WAF rule or shared store)

Status: draft (WEB-055 code half), not run yet: no host project, WAF rule or store exists ([web/public README](../../web/public/README.md), needs before go-live)
Owner: eldon

## Purpose
The public pages (`/pay`, `/accept`, `/unsubscribe`, `/store`) limit requests in [ratelimit.mjs](../../web/public/src/ratelimit.mjs). The default store is per-instance memory, so it only slows abuse on one instance. Before any real pay, unsubscribe or accept link is sent, the flood limit must be met by one of:
1. **A platform WAF rate rule on the `web/public` project (first choice):** it stops a flood before a function runs or a store is called.
2. **A shared store:** [sharedstore.mjs](../../web/public/src/sharedstore.mjs), a Redis-compatible REST pipeline endpoint reached with `fetch`, so the package still has no dependencies. The wire format is UNVERIFIED against a live store, and the provider and region are a founder decision.

Both can run together.

## Failure modes (fixed in code, tested in `web/public/src/sharedstore.test.mjs`)
| Store state | pay, accept, storefront | unsubscribe |
|---|---|---|
| Throws, times out (300 ms in the handler, 250 ms per request in the adapter) or returns a count that is not a whole number | 503 | Fails open: a valid link answers 200, a bad token 400 |
| `PUBLIC_RATE_LIMIT_STORE_*` partly set or invalid | 503 (a store that always fails, never a fallback to memory) | Fails open |
| None of the three variables set | Per-instance memory (not enough for go-live without a WAF rule) | Same |

## Preconditions
- Access to the host's environment settings and firewall for the `web/public` project. Store credentials live only there, never in the repo, a log, a ticket or chat.

## Steps
### Option 1: WAF rule
1. On the host firewall for the `web/public` project, add a rate rule on paths `/pay/`, `/accept/`, `/unsubscribe/` and `/store/`, keyed on client IP, with a limit at or below the code limits in `LIMITS` (20 per minute per ref; 10 failed token checks per minute per address), action 429. Exact rule syntax: UNVERIFIED until the host project exists.
2. Record the rule (paths, limit, window, action) in a session log.

### Option 2: shared store
1. Create the store in the approved region (founder decision) with a REST endpoint and token.
2. Set three host environment variables:
   - `PUBLIC_RATE_LIMIT_STORE_URL`: https, no credentials in it.
   - `PUBLIC_RATE_LIMIT_STORE_TOKEN`
   - `PUBLIC_RATE_LIMIT_KEY_SECRET`: 32 or more random bytes, base64url, from `node -e "console.log(require('node:crypto').randomBytes(32).toString('base64url'))"`.
   Keys leave the function only as an HMAC under this secret, so the store never holds a client address or a ref. Rotating the secret resets the counters, which is harmless because windows last 60 seconds.
3. Redeploy.

### Both options
1. Make the public domain DNS only (not proxied), or configure the trusted proxy header. Behind a proxy every visitor shares a few buckets (UNVERIFIED on the host).
2. Add host log alerts on these error events:
   - `public_pages_client_address_missing`: the platform client-address header is missing in production.
   - `public_pages_rate_limit_store_error`: the store failed, timed out or answered badly.
   - `public_pages_rate_limit_store_misconfigured`: the store variables are partly set or invalid.

   Each event is logged at most once a minute per instance and never carries the raw error.

## Verification (the row's acceptance; needs a preview deploy)
- Send more than the configured limit to one synthetic link within a minute: the response is 429 from the rule or the store.
- With the store down or unreachable (for example a wrong token on the preview only), a valid synthetic unsubscribe link still answers 200 to POST, and a pay link answers 503.
- The store-error alert fires.

## Rollback
To remove the shared store, unset all three variables and redeploy. This returns to per-instance memory, which is acceptable only while no real link is sent or the WAF rule is in place. To remove the WAF rule, disable it in the host firewall.

## Who
Eldon runs it; the partner confirms Verification before the first real link is sent.
