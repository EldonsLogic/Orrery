# Session log: opr-008-fix-sam-review-3

Date: 2026-12-06
Author: eldon
Tool and model: claude-code, Claude Sonnet 5.5
Plan IDs: OPR-008

## Summary
Fixed the partner's round-3 findings on #482: N1 a currency symbol must fit the row currency (the riyal sign only for SAR-type rows; euro, dollar, pound and yen refused on a SAR row); L1 only known currency codes count as units, so "2 VAT invoices" passes. L2 (lowercase codes, invisible characters, other spellings) stays a documented best-effort gap. Tests written first (7 failed, then 83 pass in reports; 898 pass in services/operate/tests).

## Files touched
- services/operate/reports/builder.py, services/operate/tests/reports/test_reports.py

## Decisions
- None new.

## Tokens or cost
Unknown.

## Next step
Partner re-review; L2 hardening only if wanted.
