# Session log: web-061-public-links-route

Date: 2026-12-31
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: WEB-061

Cross-lane: approved by partner (2026-12-30 19:02Z, #950 comment 8231591221)

## Summary
The signed route of the public links at the gateway, its key set and runbook, and the WEB-057 conformance suite, unchanged, over the page's real client, the route and PostgreSQL. Tier 3, stacked on #1204 and joined with #1197 at a6963c32. Nothing is live: no service hosts the route, and there is no real secret, link or payments service.

## Files touched
- `services/gateway/public_links/route.py`: the route (a WSGI application), the key set and the signature. `adapter.py`: a limit on how many calls wait for payments at once. `store.py` and `0003_number_alert.sql`: the second reason for an alert.
- `services/gateway/tests/`: `test_web_061_route.py` (no database), `test_web_061_route_postgres.py` (two companies and the conformance suite), and the alert in the three older files.
- `web/public/`: `src/gateway-conformance.mjs` starts the suite; `signToken` takes the link number the gateway made; four sentences of the README. The suite and the fixture port are as on main.
- `.github/workflows/public-port.yml`: node, and the page's sources as a trigger. `docs/runbooks/public-gateway-keys.md`: new.
- ADR-0189 and ADR-0190 where they would be untrue now. Both stay Proposed.

## Decisions
- Decided by the coordinator (security): a validly signed link whose ref is not on the list raises an alert with its own name, `public_links_ref_not_issued`. The page still gets `unknown`. It is also raised when only the document is looked at, because that is the first call a made-up accept link leads to.
- `0003_number_alert.sql` is changed in place: it is not on main yet and no database has run it.
- Every key id starts with the name of its environment, and the key set refuses any other. This keeps a secret of one environment out of another without anyone having to remember it.
- A signed body that makes no sense still spends its request id and leaves an audit row, as the wire rules say.
- At most eight calls wait for the payments service at once; the next one is a fault right away, so a slow payments service cannot stop an opt-out.

## Checked
- PostgreSQL 17.12, a throwaway server on the Mac: 83 tests of the public links pass. The suite's 14 checks pass, and it fails, each time for its own rule, when the store forgets withdrawn links, when it takes an old text, and when an alert reaches nobody.
- The guards of the route, the key set, the waiting limit and the new alert, broken one at a time in scratch copies: each turned a test red.
- The other 1,276 gateway tests: 3 errors, all in the spool tests that also fail on the Mac without this change. `web/public`: 153 pass.

## Not checked
A real host and its limits on slow callers, real TLS, load, the Vercel runtime, a real payments service. That an alert reaches a person: it is an error line in the log today.

## Tokens or cost
Unknown.

## Next step
WEB-061: a security review by another model and the partner's Tier 3 review of the gateway port. The row stays `doing` until that review is there; it is the only part of the row's text that this branch cannot meet itself.
