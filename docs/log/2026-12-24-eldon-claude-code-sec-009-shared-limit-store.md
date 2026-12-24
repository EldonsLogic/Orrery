# Session log: sec-009-shared-limit-store

Date: 2026-12-24
Author: eldon
Tool and model: claude-code / Claude Opus 5.6 (claude-opus-5-6)
Plan IDs: SEC-009

## Summary
SEC-009, the last code rest on the chat side: one rate-limit count for all servers behind a port, and each server alone with its share of the limit while the shared store does not answer (Q-562).

Checked on origin/main at 209b24a82 before the start:
- `ratelimit.py` says "not built yet" and nothing in `services/` implements a shared store. Nobody else works on it: the only SEC-009 code PRs are #270 and #799, both merged.
- Q-562, partner on #270: "Counters live in the platform's shared cache. If that cache is down, each server counts on its own, with the limits divided by the number of servers during the outage, so the effective limit does not multiply." Accepted by Eldon on 2026-11-23.
- No ADR of its own carries the limits. The design is `docs/security/chat-rate-limits.md`; ADR-0126 item 7 reuses the limiter for the report routes.
- The gateway limits are in PLT-031 (partner, todo, G3). That row depends on SEC-009.

## Files touched
- `services/operate/runtime/sharedlimit.py` (new): the `CounterStore` port and `SharedRateLimiter`.
- `services/operate/runtime/ratelimit.py`: identity and rule check, and clock check, moved into two methods the new class reuses; no change in behaviour.
- `services/operate/chat/service.py`: the limiter is asked outside the chat lock. Under the lock, one slow store answer would have held up every chat on the server.
- `services/operate/tests/runtime/counter_store_fake.py`, `test_sharedlimit.py` (new); `tests/chat/test_chat_rate_limits.py`: three tests.
- `docs/security/chat-rate-limits.md` section 7, `services/operate/README.md`, `docs/PLAN.md` (row text), `docs/open-questions.md` (Q-562 state).

## Decisions
- No ADR: Q-562 is the decision. Details chosen while building it are in the design note, section 7.
- A missing or wrong server count refuses from the first call, so it cannot stay hidden until an outage.
- The row stays `doing`: connecting a real cache needs a host. Closing it needs Eldon's word (question in the PR).

## Tokens or cost
Unknown.

## Next step
Review by a different model (RULES 42), Eldon's line-by-line, the partner's review.
