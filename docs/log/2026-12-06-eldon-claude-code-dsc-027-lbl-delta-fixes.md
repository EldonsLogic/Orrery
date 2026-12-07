# Session log: dsc-027-lbl-delta-fixes

Date: 2026-12-06
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: DSC-027

## Summary
Line-by-line delta fixes on #513 (business operations contract). Tests first: the schema's untrusted-text pattern now refuses the whole range U+2060 to U+206F (U+2065 is unassigned and slipped through). New conformance steps: BO-C-049 refuses U+E0000 in a description; BO-C-047 accepts an integer of 2^53 - 1 (INV-8), refuses -2^53 (INV-9) and refuses the token 100.00000000000000001 (INV-10). The reference engine loads vectors with a hook that rejects duplicate member names and keeps the number token; section 4.2 states both rules. One open question added (Q-802, the ADR-0076 acceptance readings).

## Files touched
- contracts/business-operations.schema.json: externalText pattern range.
- contracts/business-operations-conformance.json: BO-C-047 and BO-C-049 steps, drafts INV-8 to INV-10 with approvals.
- contracts/business-operations.md: section 4.2, duplicate member names and the token rule.
- contracts/tests/test_business_operations_contract.py: range test, loader hooks, token-aware integer check, loader test.
- docs/open-questions.md: Q-802.

## Decisions
- None new; Q-802 asks the founders which reading of ADR-0076's acceptance holds.

## Tokens or cost
Unknown.

## Next step
Eldon's line-by-line on #513 and the partner's re-check.
