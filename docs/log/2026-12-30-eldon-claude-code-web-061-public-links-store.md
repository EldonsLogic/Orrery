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

## Fix round 2 (2026-12-31, writer W34, Claude Opus 5.6)
The partner's side read 8c9f67f4 (#1202, 2026-12-30 22:34Z): one Medium, thirteen Lows. The last read for Eldon had two Lows; both are covered here. The migration has still run nowhere, so it is corrected in place.
- Medium 1: the audit table takes only a company id of the right shape, a hash of 32 bytes, a version of at most 128 characters, and the actions, answers and reasons on its fixed lists. `note_refusal` has no words of its own any more.
- Low 3: the company side can no longer withdraw an unsubscribe link, because the visitor would see "done" and no opt-out would be stored. The refusal is in the audit. The port still answers `unknown` for a link that the owner of the tables has withdrawn, as the conformance suite asks.
- Low 5: the removal steps have the grant that an owner without superuser rights needs, and say that one owner migrates every region of a server.
- Written down in ADR-0190: what a document id stands for (one deal), how one contact or one company is removed and that no end date is set (1, 8), that a start is marked and not followed (2), that the login check covers this schema only (4), `CONNECT` (6), no text or hash kept until WEB-058 (7), the two reads without an audit row (9), who separates companies on the company side (10), one opt-out for every kind of message (12), and the slips in points 6 and (a) (13).
- Checked on throwaway PostgreSQL 17.12 servers on the Mac: 33 tests pass; 10 guards broken one at a time, each turned a test red; the removal steps of the migration and of ADR-0190 ran as written, as an owner who is not a superuser, and left the other company untouched.

## Tokens or cost
Unknown.

## Next step
WEB-061: a security review by another model, the partner's Tier 3 review and answer to the question in ADR-0190; then the adapter and pay checkouts; then the signed route and the conformance run.
