# Session log: gov-020-close-human-rows

Date: 2026-12-09
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: GOV-020

## Summary
Plan review (GOV-020): twelve of Eldon's own rows set to `done` by Eldon's word, each after a read-only check that no row, code, contract, CI job or gate criterion depends on it. No new rows. No partner-owned row touched.

## Rows closed
- Human-only work, not done in the repo, tracked by the founder outside the plan: FND-003, FND-004, FND-005, FND-006, FND-007, GTM-009, GTM-013, GTM-016, LEG-016.
- BRD-016: code and copy merged (#431, #438 to #442). The native Arabic review of the site (RULES 32) is added to WEB-044's written gate before noindex is removed, so a plan row still holds it.
- DSC-022: done in fact, #394 merged. ADR-0078 is still Proposed; this follows the DSC-025 precedent (Proposed ADR, row done).
- BPL-055: done in fact, #398 merged, flipped together with DSC-022. ADR-0079 is still Proposed (as for BPL-052 to BPL-054). The two follow-up tests promised in #398 are added to BPL-066's text so they keep an owner.

## Rows checked and left open
- INF-012, WEB-043, WEB-053: work or sign-off still owed (dev host control, accountant sign-off under Q-819, open review findings on #584).
- LEG-017, LEG-018, GOV-068: legal lock or repo output still owed.
- GTM-010: the close needs edits to RULES 43 and `docs/product/pilots.md` and GTM-006's text, more than a one-line note.
- GOV-083, GOV-090, GOV-055, CE-SEC-016: partner-owned; only the partner closes them.

## Founder exception
The PLAN.md header says a row is `done` only when its output is merged. One header line now records that on 2026-12-09 Eldon closed some of his own human-only rows by his word. Nine closed rows keep Depends that are not `done` (FND-003 on GTM-007, FND-004 on GTM-006, FND-005 on LEG-010, FND-006 on GTM-006, FND-007 on LEG-010, GTM-009 on GTM-003, GTM-013 on GTM-006, GTM-016 on GTM-014, LEG-016 on LEG-010); no script checks this.

## Files touched
- docs/PLAN.md: twelve statuses, a closing note on each, one header line, WEB-044 gate item, BPL-066 follow-up tests.
- docs/log/2026-12-09-eldon-claude-code-gov-020-close-human-rows.md: this log.

## Decisions
- Founder exception above (Eldon's word, 2026-12-09). docs/PLAN.md is a shared path, so the partner reviews.

## Tokens or cost
Unknown.

## Next step
Partner review of the PLAN.md change. Open PR #512 also edits the LEG-016 line; whichever merges second rebases.
