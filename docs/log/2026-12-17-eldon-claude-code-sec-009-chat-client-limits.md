# Session log: sec-009-chat-client-limits

Date: 2026-12-17
Author: eldon
Tool and model: claude-code (Opus 5.5)
Plan IDs: SEC-009

## Summary
The web chat now shows the chat limiter's refusals (`chat_rate_limited`, `chat_limit_unavailable`) with its existing rate-limit and unavailable texts instead of the generic error, and honours a 429 `Retry-After` (whole seconds, capped at 300, same shape as `web/app/src/lib/liveData.ts`): no early retry, and the send button is held for the wait.

What is left on SEC-009 (checked on origin/main at 0ebbd4c6):
- Q-562 shared counter store with the per-server fallback: decided, but needs the platform shared cache, which does not exist yet (no cache port or infra row to build against). Not built here.
- Gateway side (edge and per-IP limits, WAF, per-tenant HTTP quotas, OTP limits, model-call budget layers): partner lane, under PLT-009, PLT-021, PLT-030 and PLT-031.
- `BudgetGuard` wiring waits for the PLT-009 gateway client (partner).
- `docs/security/chat-rate-limits.md` section 5 still says `web/app` maps no `chat_*` code; it is outside this slice's allowed paths, so it was not edited (fold into the next SEC-009 doc change).

## Files touched
- web/app/src/chat/aguiEvents.ts: `chat_rate_limited` and `chat_limit_unavailable` shown as `rate_limited` and `unavailable`.
- web/app/src/chat/aguiPort.ts: a 429 with a whole-second `Retry-After` is not retried; the wait goes on the `run_error` event.
- web/app/src/chat/events.ts, types.ts, reducer.ts: optional `retryAfter` (1 to 300) on `run_error`, kept in state, cleared on the next send.
- web/app/src/components/chat/ChatScreen.tsx, Composer.tsx: send held during the wait (typing still allowed).
- web/app/src/chat/agui.test.ts, cooldown.test.tsx: tests (written first, failed, then passed).
- docs/PLAN.md: SEC-009 row note.

## Decisions
- None. Q-261 already decided the `chat_*` codes are mapped in `web/app`; the texts reuse existing keys (no i18n change).

## Tokens or cost
Unknown.

## Next step
SEC-009: build the Q-562 shared store once the platform cache exists; update the design note section 5.

## Review follow-up (Sonnet 5.5 review of #799)
- `useChat.send` now refuses while the wait runs (suggestion chips cannot skip it); test written first.
- Composer: polite status line (`composer.wait`, `composer.ready`, ar and en) and `aria-describedby` on the held send button.
- `docs/security/chat-rate-limits.md` section 5 updated (mapped codes, hold, in-stream refusal has no wait, server enforces).
- Checks: web vitest 1333 passed, eslint on chat paths clean, tsc clean, docs, hygiene, plan independence ok. `next build` not run here (symlinked node_modules).

## Plural wait text (review item 4)
- `chat.composer.wait` now uses ICU plural forms in en (one, other) and ar (zero, one, two, few, many, other), like other count keys.
- Test written first (counts 1, 2, 3, 11 in en and ar); failed on the old text. Arabic wording still needs a native read.
- Checks: web vitest 1335 passed, tsc, eslint, tokens and RTL lint, docs, hygiene, plan independence ok.
