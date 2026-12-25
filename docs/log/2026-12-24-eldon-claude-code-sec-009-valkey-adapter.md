# Session log: sec-009-valkey-adapter

Date: 2026-12-24
Author: eldon
Tool and model: claude-code / Claude Opus 5.6 (claude-opus-5-6)
Plan IDs: SEC-009

## Summary
The next slice of SEC-009, stacked on #1005: the choice of Valkey for the shared chat limits (ADR-0156, Proposed) and the adapter behind the `CounterStore` port, off by default, tested against real servers in CI.

## Files touched
- `services/operate/runtime/valkeystore.py` (new): the adapter and its one script. `requirements-limit-store.txt` (new): its client, `valkey` 6.2.0.
- `services/operate/runtime/sharedlimit.py`: `StoreFault`, so that an adapter can give the log one fixed word, and "busy" keeps its meaning.
- `services/operate/tests/runtime/test_valkeystore.py`, `measure_limit_store.py` (new).
- `.github/workflows/limit-store.yml` (new): a job of its own, only for changes that can touch the store.
- `.github/dependabot.yml`: the new dependency file is watched.
- `docs/decisions/ADR-0156-valkey-for-the-shared-chat-limits.md` and its index row; `docs/security/chat-rate-limits.md` section 7; `docs/open-questions.md` (Q-562); `docs/PLAN.md` (row text); `services/operate/README.md`.
- Licences: `scripts/licence_policy.json`, `docs/legal/licence-register.md`, `NOTICE.md`.

## Decisions
- ADR-0156. Eldon's side, 2026-12-24, on Eldon's general word ("accept what needs accepting"): the recommended option. Eldon did not go through this point one by one and can still change it. Partner: pending.
- The store's memory is tied to the server's run id and its count of thrown-out keys, both read inside the script, so a restart, a takeover, a restored backup and a wrong policy are noticed in the same step that counts.
- The row stays `doing`: host wiring, number of servers, secret, alert and the load test on a host are left.

## Lanes
`services/operate/`, `docs/` and `scripts/` paths touched here are Eldon's or shared. Shared paths (`scripts/licence_policy.json`, `.github/workflows/limit-store.yml`, `.github/dependabot.yml`, `docs/legal/`, `docs/decisions/`) need the partner's review, as `scripts/lanes.json` says.

## Course of the work
- Two defaults of the client library had to be turned round: over TLS it does not compare the server's name with the certificate, and its errors name the address. Both have a test.
- First run on GitHub (deb148bc0): 29 tests passed against two real Valkey 9.1.5 servers. `repo-hygiene` was red: the new dependency file was not on the update list. `/services/operate` is on it now; the audit reads the file by its name. #1015 (INF-006) changes other lines of the same files; a trial merge is clean.
- A check that takes one rule out at a time, on GitHub from a throwaway branch: 28 rules, 25 turned a test red. The other three (a small step back of the server's clock, an owed hit sent twice, the time limit on a connection opened with a longer one) were gaps in the tests. Each has a test now, and the repeat turned all three red.
- One tenant's burst confirms finding F1 of #1005: with 20 ms more on the way to the store, 250 turns are admitted where 200 are allowed, still less than two limits. The numbers are in the pull request.
- Partner's round 1 of #1005, merged here with main (7c32b3cc). The adapter's part: `close()` for the connections, and a test that runs the limiter on four real refusals of a real server (full, a read-only copy, a wrong policy, a wrong password): the share, the reason in the log, and the hits handed over afterwards. The hash tag was there already. Seven rules taken out one at a time on GitHub, each turned a test red; 39 tests pass on real servers.
- The three Lows of the partner's fix-check of #1005 (a58194cb) are closed here, so that its approved head stays: how long a hand-over of many hits takes is in the design note (N1), a call after `close()` has a test (N2), and one call without an answer no longer ends the whole hand-over (N3).
- `python-tests` was red at 4f390bc39 in `test_cmp_046_reserved_fields.py`, which this change does not touch; the branch was cut before #995. The merge of main brings the fix.
- Security review at 96bf1c8d0 by Claude Sonnet 5.6 (RULES 42): passed, three Lows, closed in one push. L1: `check()` asked with the memory key only, so it missed a split server and a user without a right that counting needs; it now counts on a counter no company can have. CI got a third server, in cluster mode, for this; with the old check seven of the new tests fail there, with the new one all 51 pass. L2: `credentials` has no time limit; docstring and design note say that it must return at once. L3: the partner's answer is recorded in ADR-0156 and Q-562.
- Partner's answer, reported by the partner's coordinator on 2026-12-24, 22:52Z ([#924](https://github.com/EldonsLogic/Orrery/pull/924#issuecomment-8048723027)): yes to "SEC-009 on Valkey 9.1 with an instance of its own", in general words together with other points. The client and the shared paths: partner: pending.
- No Docker and no Valkey on the founder's machine: everything that needs a server ran on GitHub.

## Tokens or cost
Unknown.

## Next step
The reviewer's check of this push (RULES 42), the partner's yes to the client and the shared paths, the partner's own line-by-line read, then the host wiring under SEC-009.
