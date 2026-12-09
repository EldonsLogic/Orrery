# Session log: dsc-021-fix-reversal-hold-393

Date: 2026-12-09
Author: eldon
Tool and model: claude-code / sonnet-5-5
Plan IDs: DSC-021

## Summary
Fixed the blocking gap an independent Fable read found in PR #393 item 3: while a multi-match reversal is held, matched payments now carry a reversal hold (refuse refunds, voids and receipt posts, checked at execution under the payment lock), a second alert fires at 24 and 72 hours, and a named human path (AP-PAY-06, R4) assigns it. Credit-note refund against posted receipts is stated as today's fail-closed reading and raised as a question for the partner.

## Files touched
- contracts/connector-payments.md: 5.4 Correlation, 4.1, 5.6 disputes, 5.7 sweep, section 11 (reversal hold, credit-note refunds), row list.
- contracts/tests/test_payments_contract.py: tests first; hold, alert, resolution, dispute-held, execution-time, foreign-checkout void and 100/60/30 vectors.
- docs/security/action-policy-table.md: new proposed row AP-PAY-06 (an approval row, not a plan row).
- docs/decisions/ADR-0077-...md: row range now AP-PAY-01 to AP-PAY-06.

## Decisions
- None new beyond the ADR-0077 row range; 24 and 72 hours are design values for the partner, like their neighbours in 5.7.

## Tokens or cost
Unknown or approximate, if known.

## Next step
DSC-021: partner re-check, then Eldon's line-by-line. Open question for the partner: does a settled credit-note refund reduce posted receipts?
