# Session log: plt-011-expired-holds

Date: 2026-12-24
Author: partner
Tool and model: claude-code, Claude Opus 5.5 (builder sub-agent of the coordinator)
Plan IDs: PLT-011

## Summary
PLT-011 slice A: a call that was sent to a provider is always counted (Q-923, partner's answer "5. A" of 2026-12-20), and Eldon's three Lows of PR #888 (L1 pool drop, L2 burst note, L3 version table).

## Crash points, worked out before the code
The gateway marks a hold "sent" in the store before it calls the provider. A sent hold that reaches its TTL keeps counting at its estimate until a commit corrects it to the actual cost or `sweep()` charges the estimate once.

| Where the gateway stops | What the store has | Result |
|---|---|---|
| Killed before the mark | open hold, not sent | ends free at its TTL |
| The mark fails (store down or slow) | open hold, not sent | provider not called; release tried; call refused `meter_unavailable` |
| The mark landed but its reply was lost, and the release failed too | open hold, sent | charged the estimate at its TTL: it cannot be told apart from a sent call (the price of failing closed) |
| Killed after the mark, before the call left | open hold, sent | charged the estimate (same reason) |
| Killed during the provider call | open hold, sent | charged the estimate |
| Killed after the reply, before the commit | open hold, sent | charged the estimate |
| Commit landed, its reply lost, then killed | committed, actual cost | nothing more: sweep never touches a committed hold |
| Killed after the commit | committed | nothing more |
| Slow gateway: reply after the TTL, before a sweep | sent, past TTL, still counted at the estimate | commit counts the actual cost; overrun is what it exceeds the estimate by; content withheld (late) |
| Slow gateway: reply after the sweep charged the estimate | estimate in spent | commit adds actual minus estimate (can be negative) |
| Slow gateway: reply after the record was pruned | nothing | router charges only what the actual cost exceeds the estimate by, as a late charge |
| Two sweeps, or a sweep racing a commit | hold row locked by one of them | charged once: the second finds the hold ended |
| Retry of a late commit after a lost reply | committed with its operation id | the stored answer, never a second charge |

Tests per row: killed-process tests (`SentHoldProcessTests`, a real gateway process killed with SIGKILL) cover in the mark, after the mark, in the commit, after the commit and commit landed with its reply lost; "during the call" and "after the reply" leave the store exactly as "after the mark" does. The mark failing is covered with a store double (`test_no_mark_no_call`); the slow gateway, two sweeps and the retry by the shared store suite on both stores; a sweep racing commits and reservations, and the sweep's lock order, by `test_sweeps_racing_*` and `test_a_sweep_locks_the_layers_in_the_fixed_order`.

## Files touched
- services/gateway/budget_store.py: port method `mark_sent`; local store keeps sent holds counting past their TTL, `sweep()` charges their estimate once, a late commit corrects it.
- services/gateway/budget_postgres.py: `mark_sent` (asks the tenant registry first), the eighth allowed function in the role check, late outcome check loosened, Eldon's L1 (the idle pool is dropped only after a dead-server error).
- services/gateway/migrations/0002_sent_holds.sql (new): version table (L3), `hold.sent_at`, `mark_sent`, `commit_hold`, `sweep` and `attribution_of` replaced; refuses a database not at version 1.
- services/gateway/router.py: reserve, mark, send; no mark, no call; a late reply whose record was pruned is charged only above the estimate.
- services/gateway/tests: new `test_plt_011_sent_holds.py` (shared by both stores), PostgreSQL tests for killed processes, sweep lock order, L1, L3 and the registry check; two older tests changed because they encoded the old contract 6.3 (named in the PR).
- services/gateway/README.md, docs/decisions/ADR-0138 (decision 4, counts, L2 consequence; still Proposed), docs/open-questions.md (Q-923, Q-924 only).

## Decisions
- Q-923 option A (partner 2026-12-20) built; Eldon's agreement and his contract 6.3 change still needed. Q-924 answered (one cap per region).
- A sent hold is marked by setting its hold_layer rows to never expire, so the hot reservation query is unchanged (advisor's suggestion).
- Not built in this slice although the brief asked: usage events and alerts for a crash charge (nothing runs `sweep` before slice D, `events.md` has no estimate field; slice C).

## Tokens or cost
Not measured.

## Next step
PLT-011 slices B (durable unsettled charges and latch), C (crash charge events and alerts that survive a crash), D (wiring, scheduled sweep, migration runner, `ttl_margin_s` check). Plan in the slice A result.

## Fix round 1 (Eldon's review changes 1 to 5, our round 1 M1, M2, L1 to L4)
Fixer: Claude Opus 5.5, builder sub-agent. Two advisor calls.
- Change 1, M1: the provider was not reached and the release failed: the router now reports `reservation_released: false` (the marked hold is charged its estimate after its TTL). New row for the table above: "Not reached, release failed | open hold, sent | charged the estimate at its TTL; caller told false". Stale comments in router.py, README, model-gateway.md (lines 64, 66, 129, 196 and MG-005) corrected.
- Change 2: the server's statement and lock timeouts are 75% of our own attempt limit, so the server ends a blocked statement first with a SQLSTATE and the idle pool is kept.
- Change 3, L3: a late charge without a hold must again overrun by its whole amount; a sent hold released after its TTL is never charged (new shared test, which removing the local store's `_overdue.pop` now fails).
- L1: a first `mark_sent` locks the hold row, then its layers in the fixed order, then reads the clock. Proved with a 5 s pause in a scratch copy: before, cap 15 with two holds of 10 gave use 20; after, the second reservation waits and is refused (use 10). A permanent test blocks the mark on a layer until the TTL passes and expects a refusal.
- L2: a repeat mark after the TTL answers true (new shared test).
- Change 4, L4: 0002 header and README give the deploy order: stop every gateway of the region, run 0002, start the new version.
- Change 5, M2: Q-923 recorded as answered by both founders (#888 comments 7886183238 and 7886270679); ADR-0138 decision 4 lists limits (a) to (e) and the slice B notes; the ADR's L2 consequence now says the work belongs to PLT-011.
- Contract text (sections 5, 6.3, 8, header, contracts/README.md): not edited; Eldon's wording goes in only after his yes, in this PR. No merge before it.

## Round 2 leftovers (fix-check L5, L6, the random-history flake)
Fixer: Claude Opus 5.5, builder sub-agent. One advisor call. No behaviour change.
- L5: new PostgreSQL test marks a hold that has no layers. With `FOUND` in place of the `v_found :=` line (scratch copy) it fails with "hold is unknown"; with the real code it passes.
- L6: model-gateway.md 3.2 now says `reservation_released: false` also when a release was not confirmed.
- Flake: `test_random_histories_end_the_same_on_both_stores` compared a PostgreSQL store, which ages holds by the fake clock plus real time, with the local store, which uses the fake clock only. Test-only fix: fake steps are whole thousands of seconds and the TTL (29,500 s) and retention (3,600,500 s) sit 500 s off that grid, so real time under 500 s cannot cross a boundary on one store only. With a 12 ms sleep per step (scratch copy) the old test failed 3 of 3 and the new one passed 3 of 3; with 50 ms it also passed.
- Tests: PostgreSQL 17.12 in our own container (removed after): `test_plt_011_postgres` 113 OK; local PLT-011 suites 109 OK.

## Eldon's delta review, change D9 (idle connections after our own shorter clock)
Fixer: Claude Opus 5.5, builder sub-agent. Two advisor calls.
- `_run` keeps `limit_s` and passes `limit_s >= self._attempt_s` to `_once` as `full` (positionally, so the PostgreSQL test that wraps `_once` with `*args` still works). `_once` with no SQLSTATE drops the idle connections only when `full or not isinstance(exc, asyncio.CancelledError)`: his two lines as written. The failed connection is still terminated every time; SQLSTATE 08 and 57P01-57P03 still drop the others; nothing charged, released or reported changes.
- New server-free tests (`IdleConnectionTests` in `test_plt_011_budget_store.py`): two healthy idle stand-ins survive a blocked call at 2.0/4.0, 0.3/0.5 and 2.0/15.0, while every connection that ran is terminated; a full attempt with no answer drops them; a broken socket, 57P01 or 08006 drops them even on a shortened attempt; a cancelled attempt drops them only when full; 57014 keeps them.
- Broken on purpose in a scratch copy: the old rule (blocked-call test, all three pairs, and the cancel test), `full` always false (full-attempt test), `full` always true (blocked-call test), `full` alone without the second arm (dead-socket test), no SQLSTATE branch for 08/57P01 (dead-socket test), no terminate (all five tests).
- Known limits, unchanged in kind: a cancel from the caller's own time limit looks the same inside `_once` and follows `full`; waiting for a slot can still use up a full attempt; with `deadline_s` below `attempt_timeout_s` no attempt is full, so a silent server keeps the idle connections until a later error drops them.
- Tests: PostgreSQL 17.12 in our own container (removed after): `test_plt_011_postgres` 113 OK; local PLT-011 suites 114 OK.

## Contract text and Eldon's S1, S2 (the push that carries the contract text)
Fixer: Claude Opus 5.5, builder sub-agent. Two advisor calls.
Cross-lane: approved by eldon (comment on #915, 2026-12-24 09:01Z)
- S1: a failed `mark_sent` now reports `reservation_released: true` only when the release is confirmed (`router.py`); "hold not found" no longer counts as ended free. `test_no_mark_no_call` expects false for `HoldNotFound` with a failed release; new `test_a_mark_whose_answer_was_lost_is_not_reported_free` (the mark lands, its answer is lost, clock +61, sweep, the retried mark raises `HoldNotFound`; the estimate is charged and the refusal says false). The old line put back in a scratch copy fails both tests.
- Contract text: Eldon's agreed wording for sections 5, 6.3, 8, the 0.5.0 header and `contracts/README.md`, plus his S2 sentences in section 1 rule 4, "tries to release" in 6.3, our section 6 item 5 sentence and our platform-layer sentence in 6.3 (ADR-0138, limit d). No change in the request, reply or schema.
