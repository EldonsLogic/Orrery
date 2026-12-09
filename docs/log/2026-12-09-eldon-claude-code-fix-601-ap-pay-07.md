# Session log: fix-601-ap-pay-07

Date: 2026-12-09
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: DSC-033

## Summary
Main merged #393 (DSC-021), which owns action-policy ids AP-PAY-01 to AP-PAY-06 (AP-PAY-01 is the hosted checkout row). #601's `record_payment` row moves from AP-PAY-01 to AP-PAY-07, the next id free on main and on every open PR head (checked 2026-12-09). No approval rule changed meaning. Then origin/main is merged in as one merge commit.

## Files touched
- Renumber commit: contracts/business-operations.md, -conformance.json, tests/test_business_operations_contract.py (plus a test that the contract and vectors name AP-PAY-07, never AP-PAY-01), docs/security/action-policy-table.md, docs/decisions/ADR-0105 (Proposed, this PR's own), ADR-0096 and docs/architecture/record-ownership.md (#601's own references only): AP-PAY-01 to AP-PAY-07.
- docs/open-questions.md: Q-843 (owner both): is main's AP-PAY-05 (receipt posting) the same action as `record_payment` (AP-PAY-07)? The payments contract does not say; no rule changed.
- Merge commit: docs/decisions/INDEX.md keeps main's ADR-0102 cell and every row from both sides; action-policy-table.md section 14 starts from main's sentence and names `record_payment` as AP-PAY-07; #601's claim that refunds and reversals have no rows is dropped, since main has proposed rows AP-PAY-02, 03 and 06.
- Earlier #601 logs say AP-PAY-01 for this row; logs are append-only, so read AP-PAY-01 there as AP-PAY-07. The engine enforcer's disabled `AP-PAY-01` placeholder (ERP-023) predates both PRs and is unchanged.

## Decisions
- None new. Renumber only; Q-843 put to both founders.

## Tokens or cost
Not tracked.

## Next step
Sam: re-review the renumber and the merge (DSC-033). Founders: answer Q-843 before AP-PAY-05 or AP-PAY-07 is accepted.
