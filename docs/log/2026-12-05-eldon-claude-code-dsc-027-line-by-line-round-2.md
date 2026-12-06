# Session log: dsc-027-line-by-line-round-2

Date: 2026-12-05
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: DSC-027

## Summary
Applied Eldon's second line-by-line review of PR #513 (60 items at `6f809b6c`, 12 changes). Tests and vectors were written first: BO-C-030, BO-C-048, BO-C-049, the doc-table drift test and the schema test failed before the fix.

## Files touched
- contracts/business-operations.md: `submit_approved_invoice` is `user` only (item 16); the hold's natural key is `caller.service` + `holdRef`, records and lookups stay per tenant (item 20); a known bank line is looked up before the currency check (item 21); U+2028/U+2029 and tag characters named (item 24); `reconcile_required` row (item 28); every response scanned for engine names (items 2, 50); 11.7 is a go-live condition (item 53); new open question 11.8.
- contracts/business-operations-conformance.json: `forbiddenInResponses` with `hrms`; invoice permission `user` only; BO-C-030 currency step; BO-C-048 per-service holds; BO-C-049 separators and tag characters; BO-C-042 to 047 pretty-printed with no content change (item 12).
- contracts/business-operations.schema.json: U+2028/U+2029 in `externalText`; pattern on `onBehalfOf.id` and `supportGrantId` (item 34).
- contracts/tests/test_business_operations_contract.py: the reference keys holds by service, checks known lines first, refuses Cf text; scan of every response; schema test.
- contracts/examples/invalid: `roles-in-input` and `weak-idempotency-key` are single-fault (items 43, 45).
- docs/decisions/ADR-0089-business-operations-contract.md: holds per service; tenant isolation (open item 7) is a go-live condition; open item 8.

## Decisions
- Item 20 narrowed: only the hold's natural key is scoped by service. Scoping idempotency records and `get_outcome` by service would hide records from the reconciliation job and the control plane; left as open question 11.8.

## Delegated tasks
- Advisor (read-only) on the diff before push.

## Tokens or cost
Unknown.

## Next step
The partner's re-review of the changed sections, then merge per the Tier 3 rule.
