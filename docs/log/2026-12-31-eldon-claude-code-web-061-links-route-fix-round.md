# Session log: web-061-links-route-fix-round

Date: 2026-12-31
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: WEB-061

Cross-lane: approved by partner (2026-12-30 19:02Z, #950 comment 8231591221)

## Summary
One fix round on #1205 after its first read by another model, on top of #1204 at 68e44d56. Nothing is live: no service hosts the route.

The row WEB-061 is `done` in `docs/PLAN.md` with this change; its last phrase, the gateway port review, is the review of #1202, #1204 and #1205 by Sam's side, without which nothing merges.

## Files touched
- `services/gateway/public_links/route.py` and its tests; `adapter.py` joined with #1204, with the limit on calls that wait for payments on top.
- `docs/runbooks/public-gateway-keys.md`: the leak step, what a host has to do, a restored database. ADR-0189 and ADR-0190 where they would be untrue now; both stay Proposed.
- `web/public/src/`: `tokens.mjs`, `gateway-conformance.mjs`, a new `gateway-journey.mjs`, the tests that sign links, and two lines of the README.
- `web/scripts/a11y-browser/run.mjs`: one argument, because it signs links too.

## Decisions
- **After a leak** the new key goes in with the change that takes the leaked one out: an instance does not start with an empty set. A test takes the key sets out of the runbook and walks every step with them.
- **Callers nobody knows:** the route reads no byte of a body before the key id and the time fit, gives up a body after five seconds in all, and writes at most 60 lines a minute per process for unsigned calls. What only a host can do is a list in the runbook, to be ticked before anything hosts the route.
- **A signer without a link number** fails at once, where it used to make a number that the gateway refuses.
- **A key id** is the environment's name, a hyphen and a number. A gateway of another region has a name and a secret of its own, because the signature does not name the host.
- **`public_links_checkout_stuck` is not raised** when the payments service was not asked because too many calls were waiting: that says nothing about the checkout.

## Checked
- Throwaway PostgreSQL 17.12 servers on the Mac: 103 tests of the public links pass (34 store, 24 and 16 adapter, 19 route, 10 end to end with the conformance suite). 21 rules broken one at a time in scratch copies: each turned a test red, and the unbroken copy passed.
- The steps of the `web` job, one by one: tokens, lint, licences, type check, build, the unit tests (152 public pages, 308 scripts, 13 theme, 4,212 vitest), the whole accessibility pass (0 findings; Chrome 159.0.8154.113, one patch above the one in CI), the bundle check.
- The other 1,276 gateway tests: 3 errors, the known spool tests of the Mac.
- `conformance.mjs` and `fixture-port.mjs` are as on main, `0001_public_links.sql` is as in #1202.
- Own security read of the diff: what is read before the signature, how long a caller can hold the route, what an unsigned caller can write to the log, the key set in each step of the runbook. Nothing open.

## Not checked
A real host, real TLS, load, the Vercel runtime, a real payments service, Node 20 (CI has it, the Mac has 22), that an alert reaches a person.

## Tokens or cost
Unknown.

## Next step
WEB-061: a re-read of #1204 and #1205 by another model and the partner's Tier 3 review. Before a real link is sent: the list in the runbook, the part that signs links from `issue_link`, and a payments service that keeps to `ports.py`.
