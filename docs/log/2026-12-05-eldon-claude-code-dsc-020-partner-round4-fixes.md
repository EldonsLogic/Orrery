# Session log: dsc-020-partner-round4-fixes

Date: 2026-12-05
Author: eldon
Tool and model: claude-code
Plan IDs: DSC-020

## Summary
Fixes for the partner's round-4 review of #464 (findings 2, 3 and 4), found open in Eldon's re-check at 64ad5e64: PRE-101 flags stock-outs only, a shortfall becomes needs_owner only when an excluded earlier receipt exists, stock evidence is bounded per finding, and the end-to-end gap-to-request test pins each kind's disposition and no longer skips silently.

## Files touched
- services/discovery/prevalidate/checks.py: `check_stock` flags stock-out rows only; `excluded_rows` counts only excluded receipts dated on or before the shortfall (or undated); `MAX_STOCK_EVIDENCE` (20) latest receipts per finding, `related_omitted` counts the rest.
- services/discovery/prevalidate/report.py: docstring follows.
- services/discovery/tests/prevalidate/test_prevalidate_all.py: receipt under a deficit not flagged; excluded issue and later held receipt do not downgrade; bounded evidence (asserts the exact kept set of the latest receipts).
- services/discovery/gap_analysis/tests/test_gap_to_requests_e2e.py: kinds missing before #505 are xfail, not skipped; once any new kind is in `pipeline.KINDS`, a missing kind fails; vat, payroll and wps must be refused CRQ-001, integration and platform refused CRQ-018.

## Decisions
- None.

## Tokens or cost
Unknown.

## Next step
DSC-020: partner round-4 finding 1 (quote ignores the production block) lands with BPL-071 (#505); merge #505 first, then rerun the end-to-end test with no xfails. Lows 13 to 15 stay open.
