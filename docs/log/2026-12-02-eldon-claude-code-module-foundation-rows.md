# Session log: module-foundation-rows

Date: 2026-12-02
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: GOV-080, GOV-081, LEG-022, DSC-027, DSC-028, DSC-029, BPL-067, PLT-038, PLT-039, OPR-026, OPR-027, OPR-025, WEB-048, WEB-046, WEB-047, GTM-005

## Summary
Eldon's proposed plan rows for the module expansion (ADR-0076, PR #392): the M0 capability matrix, the outside-party questions, the shared-foundation pieces in Eldon's lane (v6 review section 7), the storefront, the payroll screens and the UAE provider connector.

## Files touched
- docs/PLAN.md: 15 new rows (all eldon, none depending on a partner row), all `blocked` until ADR-0076 (PR #392) is accepted.

## Decisions
- None new; rows follow ADR-0076 (Proposed). No timelines in rows (capacity guard, item 16).

## Tokens or cost
Unknown.

## Next step
- Partner: GOV-037, the G2 mixed-load benchmark with HRMS, his M0 rows, the Egypt and Qatar G1 evidence.
- Eldon: start GOV-080 (matrix) and LEG-022 (send the question lists) once #392 is approved.

## Review fixes (partner's review, same session)
- Every new row is `blocked` until ADR-0076 is accepted; GTM-005 keeps its GTM-003 dependency until then (the dated change is dropped).
- DSC-029 narrowed to the transport adapter under `connectors/` that the partner's CMP-011 calls; CMP-009 (provider chosen) and CMP-011 (integration, rigid path) unchanged.
- WEB-046 names DSC-021 (added to Depends when #393 lands), the Egypt e-receipt issuer hold and the orders-only rigid boundary.
- The partner's gate-dependency row takes a new ID, since GOV-037 is done (ADR-0076 item 3 lists the rows it moves).
