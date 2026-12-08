# Session log: bpl-071-statutory-kinds

Date: 2026-12-04
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: BPL-071

## Summary
Quote, owner approval and component request now accept the gap kinds `vat`, `payroll`, `wps` and the `not_analysed` status from DSC-020 (PR #464), and enforce `blocks_production`. Failing tests were written first (commit 30cccb24: 41 fail on the old code). Stacks on #497 (adds the row). Tier 3: rigid-zone gating and rule tables only, no tax or payroll maths.

## Files touched
- services/discovery/quote/generate.py, labels.json, README.md: accept `not_analysed` (unpriced, never requested); a statutory request must be `rigid`; `blocks_production` derived from the rows, a disagreeing summary flag refused (QTE-GAP-003); quote is never `production_eligible` while blocked, new field `blocks_production` and warning. Also accepts the Q-403 request for a missing named component (no charge, stays unpriced); without it every DSC-020 report with a missing component was refused.
- services/discovery/owner_approval/sections.py, labels.json, README.md: gaps section counts `not_analysed`, labels the three kinds (ar, en), adds `blocksProduction`; a mismatching summary flag or a quote claiming production eligibility over a blocked row is OA-012. Approval of the draft itself is not blocked (draft to owner_approved is not production).
- services/blueprint/component_request/pipeline.py, README.md: kinds accept `vat`, `payroll`, `wps`; every rigid-zone kind is refused for drafting whatever `kind_hint` says (re-judged on draft and approve).
- Tests: test_quote_bpl071_kinds.py, test_oa_bpl071_kinds.py, test_cr_bpl071_kinds.py (new); test_quote.py (one case removed: the pre-Q-403 "component kind: no requests" rule); test_owner_approval.py (counts now include `not_analysed`).
- docs/PLAN.md: BPL-071 done.

## Checks
- Red first: 41 of 44 new tests failed on the old code.
- Green: services/blueprint/tests 2666 passed; services/discovery/tests 633 passed, 5 xfailed; quote, gap_analysis, accountant_view, template_flow 272 passed (before the Q-403 fix; quote, owner approval, component request, gap_analysis re-run after: 768 passed).
- End to end (scratch, not committed): #464's real `analyse` on the trading example with VAT, payroll and WPS gives `vat.sa`, `payroll.sa`, `wps.sa` uncovered, `blocks_production` true; the quote builds (not production eligible), the owner gaps section shows them, each component request is refused with no model call. Without a country all three are `not_analysed`.

## Decisions
- None new. Applies Q-340 (not_analysed blocks a production Blueprint) and Q-403 (missing component stays unpriced).

## Tokens or cost
Unknown.

## Next step
- Needs a different-model review and Eldon's line-by-line review (Tier 3).
- Follow-up row needed: the go-live gate (simulated to live, control plane) should refuse when the gap report blocks production; not in this row's paths.
- Follow-up: the kinds `integration` and `platform` from #464 are still malformed at component request intake (quote and owner approval accept them by status, label "other").
