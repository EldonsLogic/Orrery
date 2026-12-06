# Session log: dsc-027-sam-review-fixes

Date: 2026-12-05
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: DSC-027

## Summary
Fixed the partner's review of PR #513 at `e98f87ca` (1 High, 4 Medium, 5 Low), writing the vectors first. Merged `origin/main`, because the old base branch (#436) is already merged. Answered every point on the PR.

## Files touched
- contracts/business-operations.md:
  - Reconcile settles only the lost attempt's own effect, found by its `operationId` (section 7, rule 3).
  - An import commits in one transaction, and its statement record holds the whole result. A running import holds its bank lines.
  - Roles are checked against identity and the tenant role map, deny by default. `operate_gateway` never acts as `system`. A call an agent starts is always stamped `agent`.
  - Amounts use the currency's minor-unit digits and quantities their minimal form; nothing is rounded.
  - Bank and provider text is untrusted. The connector verifies a payment before calling.
  - Added: release reasons, which refusals store nothing, who triggers reconciliation. Errors carry no free text.
- contracts/business-operations.schema.json:
  - Removed `message`. `params` holds only `field` (a JSON Pointer). `mismatch` is an enum, and `messageKey` is bound to each code.
  - New decimal patterns, plus `externalId` and `externalText`.
  - The reconcile `reason` is an enum with an optional `note`. The `sourceDigest` text now matches 4.2.
- contracts/business-operations-conformance.json:
  - New vectors BO-C-042 to BO-C-045.
  - Added `minorUnits`, `roles` and `roleAssignments`.
  - Payroll zero lines are now `0.00`; digests recomputed.
- contracts/tests/test_business_operations_contract.py: the reference follows the new rules; three new schema tests.
- contracts/examples: `message` removed; six new invalid examples.
- docs/decisions/ADR-0089-business-operations-contract.md: Decision 5 and the go-live conditions (open item 6).

## Delegated tasks
- Advisor (Opus, read-only) on the security approaches for #513 and #519. It added the following, all applied:
  - one transaction per import, with the full result stored
  - in-progress line locks
  - roles verified against identity
  - the lookup pre-read named
  - bidi characters refused, and ASCII-only ids
  - the reason enum

## Decisions
- None new. Recommendations for Eldon are in the PR reply.

## Tokens or cost
Unknown.

## Next step
Eldon's line-by-line re-check of the fixes (Tier 3), then the partner's re-review. The partner also confirms the DSC-027 status line per ADR-0076.
