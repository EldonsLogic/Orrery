# Session log: dsc-027-fable-review-fixes

Date: 2026-12-05
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: DSC-027

## Summary
Fixed the independent Fable review of PR #513 (made at `e98f87ca`). The vectors were written first: BO-C-046 and BO-C-047 failed before the fix.

## Files touched
- contracts/business-operations.schema.json: `positiveAmount` now accepts `0.50` (H1). Digit classes are ASCII `[0-9]`, never `\d` (M3).
- contracts/business-operations.md, covering H2, H3, M1, M2, M3, M5, M6, L3, L4 and the versioning rule:
  - Hashes are byte-exact; "same figures" is numeric equality.
  - The digested draft holds exact integers only.
  - Blocked keys never expire. Ids compare in binary.
  - A payment's `invoiceRef` is compared.
  - Support grant scope; `statementRef` is a label; replay after hold expiry.
  - After merge, any pattern or enum change is 0.2.0.
- contracts/business-operations-conformance.json: BO-C-046, BO-C-047, drafts INV-5 to INV-7 with their approvals. Unit `Nos` is now `pcs` (L2).
- contracts/tests/test_business_operations_contract.py: the reference applies the number rule and compares `invoiceRef`; schema tests for sub-1 amounts and ASCII digits.
- contracts/examples: unit `pcs`.
- docs/decisions/ADR-0089-business-operations-contract.md: the two canonical forms are kept on purpose.

## Decisions
- None new. H4 (roles) and M4 (refusals store no key) were already fixed at `88bf72c2`.

## Tokens or cost
Unknown.

## Next step
Eldon's line-by-line re-check of the fixes, then the partner's and Fable's re-review.
