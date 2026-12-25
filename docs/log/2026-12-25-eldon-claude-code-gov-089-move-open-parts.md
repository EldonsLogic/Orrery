# Session log: gov-089-move-open-parts

Date: 2026-12-25
Author: eldon
Tool and model: claude-code / claude-sonnet-5-6
Plan IDs: GOV-089,OPR-047,DSC-023,GTM-006

## Summary
GOV-089 set to `done` with its launch drill moved to DSC-023; the open parts of SEC-009, OPR-008 and OPR-027 copied by name into OPR-047 (Eldon, 2026-12-25, in chat: "Yes, move them"). The three rows stay `doing` until their PRs merge. SEC-009 then closes on that yes; OPR-008 and OPR-027 close only if Eldon says so again (14 of the 20 moved points are unbuilt code, and Eldon had been told "mainly switching on"), so their parts in OPR-047 are copies for now.

## Files touched
- docs/PLAN.md: rows GOV-089, DSC-023, OPR-047, GTM-006 (the pilot gate on the chat limits, so G2 keeps holding them)
- docs/security/money-kill-release.md: the drill reference names DSC-023; step 4 (records that change no state) is stricter; GOV-097 pointers now SEC-008
- docs/PLAN.md: SEC-008 takes the unanchored-engage residual
- docs/architecture/module-expansion.md, docs/product/capability-matrix.md: GOV-089 pointers now name the DSC-023 drill

## Decisions
- Eldon, 2026-12-25, to "May GOV-089, SEC-009, OPR-008 and OPR-027 close by moving their open parts to named rows?": "Yes, move them".

## Tokens or cost
Unknown.

## Next step
After #1005 and #1040 set SEC-009 to `done`. OPR-008 (after #1012) and OPR-027 (after #1003, #1013, #1011) only if Eldon says so again; if they stay open, take OPR-047 (b) and (c) out and name OPR-008 in GTM-006 for the chat host. Exact lines are in the PR text.
