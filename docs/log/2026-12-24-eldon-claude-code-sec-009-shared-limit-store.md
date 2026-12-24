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
- `services/operate/chat/service.py`: the limiter is asked outside the chat lock. Under the lock, one slow store answer would have held up every chat on the server. The run is registered when it is claimed, so "stop" works while the limiter waits.
- `services/operate/tests/runtime/counter_store_contract.py` (the store's contract for any adapter), `counter_store_fake.py`, `test_sharedlimit.py` (new); `tests/chat/test_chat_rate_limits.py`: four tests.
- `docs/security/chat-rate-limits.md` section 7, `services/operate/README.md`, `docs/PLAN.md` (row text), `docs/open-questions.md` (Q-562 state).

## Decisions
- No ADR: Q-562 is the decision. Details chosen while building it are in the design note, section 7.
- A missing or wrong server count refuses from the first call, so it cannot stay hidden until an outage.
- The row stays `doing`. The adapter, the host wiring, the server count, the secret, the alert and the load measurement have no other owner and are named in the row.

## Course of the work
- Tests first (939f6b1ed). Against the old chat service, two tests failed: the limiter was asked under the chat lock, and a second message waited for it.
- First design held a place for each call while the store was asked. During a hanging outage, a flood of refused calls could then take the places of other users of the tenant. Now only settled calls count, under the lock that also records them.
- First GitHub run (463d276ef): the Operate step stopped because a refusal log line with a broken character could not be sent between the parallel test processes. The test was changed; the code was not the cause.
- Full suites ran on GitHub (coordinator, to spare the local queue). Local only: one run that takes one rule out at a time.
- Review of 01bb6622e by Claude Sonnet 5.6: changes requested, fixed in one push. M1: a refusal from the store is remembered until its wait is over, one tenant holds at most two of the eight store calls, a free slot goes to the tenant served longest ago, and a full slot list no longer reads as "too fast". M2: more servers than the smallest limit is a wrong setup, logged when the limiter is built. M3: the contract tests take any adapter and also run on a store in another process. L4: a failover or restore must start `memory_s` at 0 (port, design note). L5: PR text.
- Local check that takes one rule out at a time: 35 cases, 31 turned a test red. The other four were gaps in the tests (a refusal learned while a call waits, the first answer after a store restart, one person in two companies, hits handed over once). The tests now cover them; the repeat of these four is recorded in the PR.
- Partner's round 1 at cdb355f3d (Claude Sonnet 5.5, posted for sayegh9): approved, 3 Medium and 5 Low, all closed in one push.
  - M1: a wrong clock reading in the middle of a call no longer keeps a full window closed until a restart.
  - M2 (and F1 of our own fix check): a tenant with more calls waiting than its two slots serve gets the server's share on top. Written down with measured figures; refusing instead would go against Q-562.
  - M3: after three calls in a row without an answer the store is left alone for a second; then one call tries it. A tenant's own queue does not count as a failure while the store answers anybody.
  - L1, L2: counters are tidied 256 at a time, and the hand-over takes one call per tenant and passes over a busy one.
  - L3: rule 1.2 names the in-process limiter. L4: a test for the turns of waiting tenants. L5: `close()`, store calls on daemon threads so that a hung store cannot hold up the end of a process, and the notes on processes, key secret and hash tag.
  - Real errors of a real store (full, read-only, wrong password) and the adapter's own `close()` belong to the adapter, #1040.
- Against the old limiter 15 of the new test cases fail. One rule at a time taken out of the new code: 21, of which 20 turned a test red at once. The last, a queue that counts as a failure, had a test that depended on timing. It is rewritten, and the repeat turned it red.

## Tokens or cost
Unknown.

## Next step
The partner's own line-by-line read (Tier 3) and Eldon's. Next slice of SEC-009: the adapter for a real cache, tested in a CI service container, once the founders have chosen the product.
