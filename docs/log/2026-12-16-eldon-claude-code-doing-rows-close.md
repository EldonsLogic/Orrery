# Session log: doing-rows-close

Date: 2026-12-16
Author: eldon
Tool and model: claude-code, Claude Opus 5.5 (advisor Opus 5.5)
Plan IDs: GOV-020,GOV-080,QA-026,LEG-006,LEG-018,CMP-050,GOV-087

## Summary
GOV-020 periodic plan review: classified all 84 rows in `doing` on main (49 Eldon, 35 partner) as done now, close with a non-repo item, done on merge, or real work left; flipped five Eldon rows (GOV-080 done now; LEG-006, LEG-018, CMP-050 and GOV-087 closed with their non-code item moved to the founder's Info-needed list, on Eldon's rule of 2026-12-16 relayed by his coordinator) and removed stale "blocked until" text whose blocker has merged.

## Rows flipped to done (evidence)
- GOV-080: capability matrix on main by #625; partner signature by #652; both `Signed:` lines are in `docs/product/capability-matrix.md` section 9, which is the row's done condition.
- QA-026 was flipped in the first commit and set back to `doing` in the second: `web/scripts/check-bundle-engine-gpl.mjs` scans only `app/out`, `marketing/out` and the mobile and desktop dist folders, not `web/public` (#560) or `web/storefront` (#682), so "every shipped web bundle" is not met. Next slice: add both to the scanned folders (build them in the `web` job first), with planted-violation tests; then add `web` to the required checks of the `main` ruleset (Eldon).
- LEG-006: research and ADR-0074 option C merged (#388, #407). Moved: counsel's written answer on ADR-0074 uncertainties 3 to 6 and the cited statute texts; counsel before anything that conveys a copy (LEG-017).
- LEG-018: counsel brief merged (#501). Moved: counsel's written answer on whether a customer-visible open-source notice is required.
- CMP-050: research note merged (#499). Moved: ETA supplier PDF transcription, ETA enquiry on issuer wording and ERP approval, GTA check, vendor API terms.
- GOV-087: record-owner table, outbox and reconciliation design merged (#534); Eldon's approval recorded (#595). Moved: accept ADR-0089 and ADR-0092, then set ADR-0096 to Accepted.

## Stale text removed (blocker merged)
- OPR-008: "blocked until OPR-029 (PR #528...)" twice; #528, #635 and #661 are merged.
- PLT-038, OPR-027, WEB-048: "blocked until ADR-0076 (PR #392) is accepted"; ADR-0076 Accepted by #557.
- WEB-046, WEB-047: the same clause plus "and its capability-matrix cell is signed (item 18)"; both founders signed the matrix (#625, #652).

## Rows left open on purpose
- WEB-032, WEB-033, WEB-034: screens merged (#685, #690, #693, #695) but the partner's review Medium and Low findings were not fixed, and the native Arabic read (RULES 32) is owed.
- All other rows: real work left or a review owed; the full table is outside the repo with the coordinator.

## Files touched
- docs/PLAN.md: GOV-080, LEG-006, LEG-018, CMP-050, GOV-087 to done (the last four with the moved-item note), stale text on six Eldon rows (QA-026 unchanged in the end).
- docs/log/2026-12-16-eldon-claude-code-doing-rows-close.md: this log.

## Decisions
- None.

## Tokens or cost
Unknown.

## Next step
- GOV-080 follow-up: the header of `docs/product/capability-matrix.md` still says "draft, unsigned" (docs/product, Eldon lane).
- QA-026: scan `web/public` and `web/storefront` builds, then Eldon adds `web` to the required checks of the `main` ruleset.
