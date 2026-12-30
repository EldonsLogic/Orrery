# Session log: web-061-public-links-store

Date: 2026-12-30
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: WEB-061

Cross-lane: approved by partner (2026-12-30 19:02Z, #950 comment 8231591221)

## Summary
The gateway's store behind the public links (pay, unsubscribe, accept, storefront), with PostgreSQL tests in a workflow of its own. Tier 3. Nothing is live, and the row stays open.

## Files touched
- `services/gateway/public_links/` (new): the migration and the store. No existing file of `services/gateway` changed.
- `services/gateway/tests/test_web_061_postgres.py` (new)
- `.github/workflows/public-port.yml` (new): the one step in the checks.
- `docs/decisions/`: ADR-0190 (Proposed) and its index line. `docs/PLAN.md`: WEB-061 `doing`, the same edit as in #1197.

## Decisions
- ADR-0190, Proposed. Q-844 was answered by Eldon on 2026-12-30 (#950 comment 8234431486): "Yes, each kept as a record (Recommended)".
- Cut in two, because the whole gateway half came to about 1,400 lines. The adapter (field checks, alerts) and the checkouts of pay links are the next PR.
- Documents, contacts and storefronts are rows the company side writes ahead of time, where the plan had services asked during the call. Reason: a new version of a text cannot slip in between the answer and the record.

## Fix round 1 (2026-12-30, writer W29, Claude Opus 5.6)
The read of 8481747c for Eldon asked for two Mediums and seven Lows; the partner's side has not written on the PR yet. The migration has run nowhere, so it is corrected in place.
- Medium 1, two links for one document both started things: the mark is now per company, document and version. Acceptances of one document take turns, so two links used at the same moment give one start and two records.
- Medium 2, audit rows: a published text is named by document and version, a shop address by the address and whether it was put up or taken down.
- Lows: (1) the store sets the life of an unsubscribe link, ten days more than the page's ten years; (2) a new version against an acceptance has a test; (3) the audit table refuses identifiers and words of a wrong shape or length; (4) a request id serves one operation on one link, and the comment says that the caller must stop at a second claim; (5) logins and removal are written at the top of the migration and were tried on an empty server; (6) a login with too many rights has its own name in the log, and ADR-0190 says when it is refused; (7) U+2066 to U+2069 are refused in a title.
- Added: the list of issued links. Eldon, by button, 2026-12-30, on ADR-0189: "Server checks its own list (Recommended)" (#950 comment 8235478461). `issue_link` makes the link number too, the store keeps its hash, and a number not issued with that ref is refused in the transaction of the effect. It is here and not in the next PR because the store already held ref, purpose, expiry and withdrawal; only the number was missing.
- ADR-0190's open question: Eldon, by button, 2026-12-30, "Yes, name the link (Recommended)" (#950 comment 8235490963). The partner's answer is owed.
- Checked on a throwaway PostgreSQL 17.12 on the Mac: 32 tests pass; 23 guards broken one at a time, each turned a test red.

## Tokens or cost
Unknown.

## Next step
WEB-061: a security review by another model, the partner's Tier 3 review and answer to the question in ADR-0190; then the adapter and pay checkouts; then the signed route and the conformance run.
