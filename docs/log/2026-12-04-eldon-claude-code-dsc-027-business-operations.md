# Session log: dsc-027-business-operations

Date: 2026-12-04
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: DSC-027

## Summary
Business-operations contract 0.1.0 (ADR-0076 item 6) with ADR-0089, conformance vectors and a reference test, stacked on PR 436; the failing test was committed first.

## Files touched
- contracts/business-operations.md: the contract (six narrow writes, two lookups, idempotency and natural keys, unknown outcome reconciled before retry, permissions, errors, faults, open questions).
- contracts/business-operations.schema.json: request, response, inputs, result and error shapes.
- contracts/business-operations-conformance.json: 23 vectors (BO-C-001 to 023) with seven simulated faults.
- contracts/examples/business-operations-*.json and examples/invalid/business-operations-*.json: 4 valid, 8 negative samples.
- contracts/tests/test_business_operations_contract.py: schema, sync and behaviour tests against an in-memory reference; mutation spot checks catch the rules.
- contracts/README.md: index row. docs/decisions/ADR-0089-business-operations-contract.md and INDEX.md row.
- docs/PLAN.md: DSC-027 blocked to doing (ADR-0076 merged in PR 392).

## Decisions
- ADR-0089 (Proposed, Tier 3): see the file. ADR-0089 claimed in the shared notes (DSC-028 holds 0090).
- ADR-0076 is cited in plain text, not linked: the base branch (PR 436) predates its merge on main.

## Delegated tasks
- Sonnet reviewer, read-only, on the diff (cross-model review): 11 findings, no double effect in the reference itself. Fixed: reconcile fence against a late commit (BO-C-019, 020), natural key enforced atomically in the effect's transaction (MUST, engine-side concurrency test), lookups limited to the target write's services (BO-C-021), unknown import holds its bank lines (BO-C-022), unique lineRefs and payments above zero (BO-C-023), per-operation completed fields, replay wording for unknown, RFC 8785 note, unused `invalid_line` dropped. Left open (contract 11.6): per-role user checks and approval-store rules belong to the engine side and approval store. Mutation spot checks catch each new rule.

## Tokens or cost
Unknown.

## Next step
- Eldon's line-by-line review (Tier 3) and the partner's review; then the engine side in the partner's lane (needs a plan row) and PLT-038 on these vectors.
- Open questions in contract section 11 (UNVERIFIED): statement-line fingerprint, key retention, partial reservation for POS, idempotency record in the effect's transaction, line limits.
