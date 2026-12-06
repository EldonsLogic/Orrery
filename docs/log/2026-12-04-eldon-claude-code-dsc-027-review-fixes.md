# Session log: dsc-027-review-fixes

Date: 2026-12-04
Author: eldon
Tool and model: claude-code, Sonnet 5.5 then Opus 5.5 (advisor: Opus 5.5)
Plan IDs: DSC-027

## Summary
Fixed the round-1 review on PR #513 (business-operations contract 0.1.0): tenancy (High), the five Mediums and the Lows that are defects; 34 vectors, 55 tests pass.

## Files touched
- contracts/business-operations.md: section 4.3 tenancy (`tenant_not_served`, check order, per-tenant scope, security log); principals fail closed; owner-only release; hold window and engine-side expiry; `natural_key_conflict` and bank-line `conflict` items; `in_progress` turns `unknown` after deadline plus grace; error `messageKey` and `params` (message internal only); new faults; out-of-scope list; nits.
- contracts/business-operations.schema.json: principal `if`/`then`, `messageKey`/`params`, new error codes, `conflict` item.
- contracts/business-operations-conformance.json: `state.now`, `otherTenants`, three callers, vectors BO-C-024 to BO-C-034.
- contracts/tests/test_business_operations_contract.py: reference serves several tenants with one store each; slow commit, grace, clock; error checks.
- contracts/examples: messageKey on the error example; two new invalid principal examples.
- docs/decisions/ADR-0089-business-operations-contract.md, docs/PLAN.md: matching wording.

## Decisions
- Cross-tenant refusal uses its own code `tenant_not_served` (advisor's advice), not `permission_denied`; cross-tenant lookups answer `not_found`.
- Proposed values, UNVERIFIED: 24-hour maximum hold, 30-second grace.

## Tokens or cost
Unknown.

## Next step
Eldon's line-by-line pass on #513 (DSC-027); ADR-0076 status line flip is outside this PR.
