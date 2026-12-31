# Session log: web-061-links-route-fix-round-3

Date: 2026-12-31
Author: eldon
Tool and model: claude-code / claude-opus-5-6 (writer W48, for the coordinator)
Plan IDs: WEB-061

Cross-lane: approved by partner (2026-12-30 19:02Z, #950 comment 8231591221)

## Summary
The answers to the partner side's first read of #1205 (one Medium, five Lows). The branch is joined with the new heads of #1204 and #1197. Nothing is live.

## Files touched
- `services/gateway/public_links/route.py` and its tests.
- `docs/runbooks/public-gateway-keys.md`: "Production only", which secrets are refused, the lines of 401, two more boxes for whoever hosts the route.
- The joins: ADR-0189, ADR-0190 and `web/public/README.md` had both sides' words put together by hand.

## Decisions
- **M1** is closed in #1197, where its cause sits: a preview or an unknown deploy with the production settings asks no gateway. This branch holds it, and step 2 of the first setup says "Production only".
- **L1:** calls that got 401 have 60 log lines a minute of their own; all other unsigned calls share another 60. Both stay capped, because anyone can cause either.
- **L2:** route and page refuse a secret with fewer than 16 different characters and the published one of the test vectors.
- **L3:** a test asks that the signature goes through the constant-time compare and that its answer alone decides. With `==` it is red.
- **L4** stays: key ids are not secret, and telling them apart gives a caller nothing.
- **L5, what the `done` of WEB-061 means:** the row is `done` in this PR and so on `main` only after the partner side's review. It covers the adapter, tenant isolation, replay and audit controls, and the conformance run. Both founders still have to accept ADR-0189 and ADR-0190, the partner owes an answer on point 7 of ADR-0189, and both founders owe one on Q-1035. Before a real link goes out these are also needed: a service that hosts the route and loads its keys, the part that signs links with what `issue_link` gives, a payments service that passes `AmountTests` (DSC-023), alerts that reach a person, end dates for the rows (ADR-0190), and the flood limit of WEB-055.

## Checked
- Throwaway PostgreSQL 17 on the Mac: 118 tests of the public links pass, the unchanged conformance suite over the page's client, the route and PostgreSQL among them. 155 tests of the public pages pass.
- Nine rules of the route broken one at a time in scratch copies, each turned a test red; the unbroken copy passed. Those of #1197 and #1204 are in their logs.
- Docs, hygiene, secrets, lanes, plan independence, trail, contracts.
- Own security read of the diff: no secret in an error or a line, no way to use up the lines of 401 with other calls, no change to the order of the checks or to what is signed.

## Not checked
A real host, Vercel, a real payments service, load, that an alert reaches a person.

## Tokens or cost
Unknown.

## Next step
WEB-061: a short read of the change by the partner's side, then its formal approvals in the order #1197 and #1202, #1204, #1205.
