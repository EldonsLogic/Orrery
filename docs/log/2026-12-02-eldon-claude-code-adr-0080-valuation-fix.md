# Session log: adr-0080-valuation-fix

Date: 2026-12-02
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: GOV-079

## Summary
ADR-0080 revised (still Proposed) for the agreed module expansion: the engine is the only valuation calculator, HRMS records are read through the adapter, and points 2 and 3 use the partner's import wording from his go on the v6 review.

## Files touched
- docs/decisions/ADR-0080-ip-boundary-business-logic-outside-the-engine.md: valuation removed from our services' list (the engine calculates, we supply approved configuration); statutory files per market; points 2 and 3 in the partner's wording; point 4 reads HRMS through the adapter under ADR-0076 item 8, with the payroll service as the one salary writer; QA-031 named in point 5; HRMS consequence updated.
- docs/PLAN.md: merged main (kept both sides of the conflict); GOV-079 text; QA-022 now covers `services/` and `connectors/`.

## Decisions
- None new; follows ADR-0076 (PR #392) and the partner's conditions 1 and 2.

## Tokens or cost
Unknown.

## Next step
- QA-022 script (PR #413) widened to `connectors/`; QA-031 licence check in its own PR.
