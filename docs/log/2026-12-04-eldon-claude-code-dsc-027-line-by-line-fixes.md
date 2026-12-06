# Session log: dsc-027-line-by-line-fixes

Date: 2026-12-04
Author: eldon
Tool and model: claude-code, Sonnet 5.5
Plan IDs: DSC-027

## Summary
Applied the 13 changes from Eldon's line-by-line review of PR #513 (items 5, 6, 7, 8, 11, 13, 14, 20, 21, 22, 25, 28, 31). 41 vectors (7 new, BO-C-037 to BO-C-041 and updated fixtures), 131 contract tests pass.

## Files touched
- contracts/business-operations.md: support grant validation (4.2); RFC 8785 library required, draft may hold numbers and non-ASCII keys (4.2, 6); check order context, version, tenant, permission, input (4.3); `fileDigest` audit-only, calendar-invalid dates `invalid_request` (5); second release vs release after expiry (5); details key cap and engine-name scan (8); vector list.
- contracts/business-operations.schema.json: `idempotencyKey` ULID or UUID; `roleIds` only for user and `supportGrantId` only for support; `details` closed to five keys.
- contracts/business-operations-conformance.json: all keys now ULIDs; support grants in state; new vectors BO-C-037 (RFC 8785 digest), 038 (check order and audit store), 039 (calendar-invalid values), 040 (no draft held), 041 (support grant revoked, other tenant's); `forbiddenInErrors` and `detailsKeys`.
- contracts/examples/invalid/: four new invalid examples (system with roles, user with grant, weak key, unknown details key).
- contracts/tests/test_business_operations_contract.py: reference reordered (item 25), grants, RFC 8785 canonical form, calendar check, no-draft branch, ValueError caught; drift test for the 4.2 table; engine-name scan over every error string; details key check.
- docs/decisions/ADR-0089: Decision 5 sentence on digest recomputation.

## Decisions
- `fileDigest` is audit-only (the review allowed either); no ADR needed.

## Tokens or cost
Unknown.

## Next step
Eldon's re-check on #513, partner review, then the engine-side row.
