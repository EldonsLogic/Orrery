# Session log: dsc-027-sam-round4-lows

Date: 2026-12-06
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: DSC-027

## Summary
Fixed the partner's open Lows on PR #513 (12, 14, 15, 16 and the tag-block Low of his 8ff3fae6 fix-check) and his status comment on ADR-0076; merged origin/main. Tests written first (three failed before the fix); 207 contract tests pass.

## Files touched
- contracts/tests/test_business_operations_contract.py: exact JSON integer limit is 2^53 - 1; the engine refuses the whole Tags block U+E0000 to U+E007F; three new tests (limit, fixture digests survive a double round trip, tag block).
- contracts/business-operations-conformance.json: BO-C-047 INV-6 now uses 2^53 (exact as a double) with its digest recomputed, so it tests the limit, not a digest mismatch; title wording.
- contracts/business-operations.md: section 4.2 limit 2^53 - 1 and ADR-0092 marked proposed (PR #519); section 5 names the whole Tags block and says a later payments connector contract (DSC-021) defines the verify check.
- contracts/business-operations.schema.json: externalText description names the whole Tags block.
- docs/decisions/ADR-0089-business-operations-contract.md: ADR-0092 marked proposed; ADR-0076 is still Proposed; ADR-0089 is not Accepted before ADR-0076.
- docs/PLAN.md: DSC-027 row no longer claims ADR-0076 acceptance.

## Decisions
- None. Open for the founders: whether DSC-027 stays `doing` while ADR-0076 is Proposed.

## Tokens or cost
Unknown.

## Next step
Partner re-check of this delta and Eldon's line-by-line; ADR-0076 acceptance by both founders before ADR-0089 is Accepted (DSC-027).
