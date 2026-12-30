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

## Tokens or cost
Unknown.

## Next step
WEB-061: a security review by another model, the partner's Tier 3 review and answer to the question in ADR-0190; then the adapter and pay checkouts; then the signed route and the conformance run.
