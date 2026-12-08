# Session log: dsc-027-review-fixes-2

Date: 2026-12-04
Author: eldon
Tool and model: claude-code, Sonnet 5.5
Plan IDs: DSC-027

## Summary
Fixed the two Mediums and the defect-class Lows from the Sonnet cross-model re-review of PR #513. 36 vectors, 118 contract tests pass.

## Files touched
- contracts/business-operations.md: approval digest is recomputed by the engine side from the lines or the held draft (4.2); natural-key conflict extended to every single-key operation and the key stays bound after hold expiry (section 6); `in_progress` retry wording; audit destination for pre-tenant refusals; vector list.
- contracts/business-operations-conformance.json: draft invoice state, digests now real hashes, BO-C-009 per-input approvals, new vectors BO-C-035 and BO-C-036.
- contracts/tests/test_business_operations_contract.py: reference recomputes the digest and compares stored input on a natural-key hit.

## Decisions
- Digest definition fixed in the contract (SHA-256 of RFC 8785 JSON of the posted figures) so both sides agree; payroll and invoice figures are bound by it, so a changed figure fails with `approval_required` before it can conflict.
- A natural key stays bound after a hold expires; a new hold needs a new `holdRef`.

## Tokens or cost
Unknown.

## Next step
Eldon's line-by-line pass on #513.
