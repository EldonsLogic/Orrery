# Session log: dsc-021-fix-hold-per-reversal-393

Date: 2026-12-09
Author: eldon
Tool and model: claude-code / sonnet-5-5
Plan IDs: DSC-021

## Summary
Second Fable read of PR #393 (head ce14afad) found one blocking gap: the reversal hold was one flag cleared on every matched payment when one reversal resolved, so a second held reversal on the same pair (a second partial refund has its own apply key, 5.5) was left unprotected. The hold is now kept per held reversal, keyed by its gateway object ref; a payment stays held while any held reversal still matches it. The AP-PAY-06 vector now pins SOD-DIFF, no fallback, break-glass not allowed and the 4.3 binding line. The credit-note question is Q-840.

## Files touched
- contracts/connector-payments.md: 5.4 Correlation (hold kept per held reversal), section 11 reversal hold wording.
- contracts/tests/test_payments_contract.py: two-held-reversals vector, single-match vector, AP-PAY-06 row and binding assertions.
- docs/open-questions.md: Q-840 (credit-note refund vs posted receipts, fail-closed reading, for the partner). Not a plan row.

## Decisions
- None new. The recheck's non-blocking notes (binding without amount or kind, re-read versus the human's choice, no exit for a reversal that belongs to neither payment, tool schema) are left as open points for the security review; no behaviour invented.

## Tokens or cost
Unknown or approximate, if known.

## Next step
DSC-021: partner re-check of the new commit, then Eldon's line-by-line and the security review.
