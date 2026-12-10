# Session log: web-055-rate-limit-store

Date: 2026-12-09
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: WEB-055

## Summary
WEB-055 code half: a shared rate-limit store adapter, hardened store failure modes and alarm events for the public pages. The WAF rule or store setup, the host alerts and the preview acceptance run are still owed, so the row stays `doing`. The branch is stacked on `web-056-per-purpose-keys` (PR #630) because both change `web/public/src/handler.mjs`.

## Files touched
- `web/public/src/sharedstore.mjs` (new): a REST pipeline store using `fetch` only. It sends only keyed-hash keys (HMAC under `PUBLIC_RATE_LIMIT_KEY_SECRET`), with https and no credentials in the URL, a 250 ms timeout and strict reply parsing. Every fault throws. `storeFromEnv` returns memory when no variable is set and a store that always fails when the config is partial or invalid; it never falls back to memory.
- `web/public/src/ratelimit.mjs`: `check` and `isFull` throw on a count that is not a whole number (`NaN` used to refuse everyone or switch the guessing brake off). `hit` now receives the window length.
- `web/public/src/handler.mjs`: every store call has a deadline (`storeTimeoutMs`, default 300). Store faults and a missing client address log stable error-level events, at most once a minute per instance.
- `web/public/api/index.mjs`: wires `storeFromEnv`.
- `web/public/src/sharedstore.test.mjs` (new), `handler.test.mjs` (logger `warn` changed to `error`).
- `docs/runbooks/public-rate-limit.md` (new) and its index row; `web/public/README.md` go-live item 3; `docs/PLAN.md` WEB-055 set to `doing`.

## Decisions
- No ADR. The adapter follows the Upstash REST pipeline format (https://upstash.com/docs/redis/features/restapi, accessed 2026-12-09), UNVERIFIED against a live store. The provider and region are a founder decision, listed in the PR body.
- Tier 3: an abuse control on pay and accept links, plus a new credentialed outbound call.

## Tokens or cost
Unknown.

## Next step
- WEB-055 remainder (founder or host): the WAF rule or store, DNS only or the trusted proxy header, alerts on the three events, and the preview acceptance run.
- WEB-048 is still `doing`; WEB-055 depends on it.
