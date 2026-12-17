# Session log: bpl-062-lbl-delta3-human-floor

Date: 2026-12-16
Author: eldon
Tool and model: claude-code / claude-opus-5-5
Plan IDs: BPL-062

## Summary
PR #747 line-by-line delta 3, items 3, 4, 5 and 14 applied as the Fable check wrote them, and rule 3 (human floor) now enforced by the compiler (CMP-MAP-012), which the same check found unenforced (a finding is fixed in the PR where it turns up).

## Files touched
- contracts/engine-rigid-fields.json: `ledgerRecords` adds Loyalty Point Entry (item 3); `ledgerRepostRecords` adds Unreconcile Payment and Process Payment Reconciliation (item 4); `engineConfigRecords` adds 18 automation, code, sign-in, access and data-out records (item 5). Notes cite the doctype paths at the pinned tags; behaviour UNVERIFIED on a bench. Version stays 0.3.0 (unmerged).
- contracts/engine-mapping.md: rule 10 names the new records; rule 3 states what the compiler refuses (CMP-MAP-012). Version stays 0.4.0 (unmerged).
- services/blueprint/compiler/rigid.py: entry-level hint "remove this record from the entry" (item 14); `method_records` and `entry_records` helpers for the floor check.
- services/blueprint/compiler/mapping.py: `_check_human_floor` (CMP-MAP-012): a submit or cancel (by `blueprintAction` or method verb) of a posting entry, its child, its source, or a record a posting entry maps, without `humanFloor: true` is refused in every environment and status; an operation that names no mapped entry fails closed.
- services/blueprint/tests/compiler/test_cmp_rigid_targets.py, test_cmp_operation_method.py: tests first (the floor tests fail without the check).

## Decisions
- Rule 3 enforcement trusts the declared `ledgerEffect`; Journal Entry and Period Closing Voucher declared `none` stay open under Q-898 (2), a founder decision.
- Q-895 in the delta-2 log means Q-898 (renumbered when main was merged).
- Security review (Sonnet, different model) of the floor check: two Medium (a `toEntity` resolved by name only, so a second entry on a posting record declaring `none` passed; an unmapped `toEntity` did not fail closed) and two Low (child of a posting entry; `fromEntity` ignored). All four fixed with tests. Re-review of 370688fe: those four closed, no High or Medium; two Low (a row record named only in the method; a child entry with a ledger effect under the submitted parent) fixed with tests in the follow-up commit.

## Tokens or cost
Unknown.

## Next step
- Checks: services/blueprint/tests 4419 passed, evals/tests 611 passed and 22 xfailed, contracts/tests 1309 passed, repo hygiene OK (Python 3.12 scratch venv). Human line-by-line review of this delta still needed (Tier 3). Q-898 for Eldon.
