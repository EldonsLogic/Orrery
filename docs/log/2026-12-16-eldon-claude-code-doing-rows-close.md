# Session log: doing-rows-close

Date: 2026-12-16
Author: eldon
Tool and model: claude-code, Claude Opus 5.5 (advisor Opus 5.5)
Plan IDs: GOV-020,GOV-080,QA-026

## Summary
GOV-020 periodic plan review: classified all 84 rows in `doing` on main (49 Eldon, 35 partner) as done now, close with a non-repo item, done on merge, or real work left; flipped the two Eldon rows that qualify and removed stale "blocked until" text whose blocker has merged.

## Rows flipped to done (evidence)
- GOV-080: capability matrix on main by #625; partner signature by #652; both `Signed:` lines are in `docs/product/capability-matrix.md` section 9, which is the row's done condition.
- QA-026: bundle engine/GPL check by #461 and #596 (`web/scripts/check-bundle-engine-gpl.mjs`, planted-violation tests in `check-bundle-engine-gpl.test.mjs`, the `web` job always reports). Open item moved to the founder's Info-needed list: the `web` check is not yet in the required status checks of the `main` ruleset (today: docs-gate, secret-scan, repo-hygiene, pr-log-gate, licence-scan), so "enforced" holds only once Eldon adds it.

## Stale text removed (blocker merged)
- OPR-008: "blocked until OPR-029 (PR #528...)" twice; #528, #635 and #661 are merged.
- PLT-038, OPR-027, WEB-048: "blocked until ADR-0076 (PR #392) is accepted"; ADR-0076 Accepted by #557.
- WEB-046, WEB-047: the same clause plus "and its capability-matrix cell is signed (item 18)"; both founders signed the matrix (#625, #652).

## Rows left open on purpose
- WEB-032, WEB-033, WEB-034: screens merged (#685, #690, #693, #695) but the partner's review Medium and Low findings were not fixed, and the native Arabic read (RULES 32) is owed.
- LEG-006, LEG-018: counsel's written answer, which could create repo work (ADR-0016, LEG-017).
- All other rows: real work left or a review owed; the full table is outside the repo with the coordinator.

## Files touched
- docs/PLAN.md: GOV-080 and QA-026 to done (QA-026 with a note), stale text on six Eldon rows.
- docs/log/2026-12-16-eldon-claude-code-doing-rows-close.md: this log.

## Decisions
- None new. Closing QA-026 with its last step on the founder's list follows the 2026-12-09 founder exception in the PLAN header.

## Tokens or cost
Unknown.

## Next step
- GOV-080 follow-up: the header of `docs/product/capability-matrix.md` still says "draft, unsigned" (docs/product, Eldon lane).
- Eldon: add `web` to the required checks of the `main` ruleset (QA-026).
