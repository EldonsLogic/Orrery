# Session log: bpl-062-lbl-delta5

Date: 2026-12-16
Author: eldon
Tool and model: claude-code / claude-opus-5-5
Plan IDs: BPL-062

## Summary
PR #747 line-by-line delta 5, items 1, 6 and 12 (Eldon chose CHANGE, option B on each): `workflow_state` is a reserved document key, rule 10 wording and decision citation fixed, and `docstatus` on each child-table field target is pinned by a test.

## Files touched
- services/blueprint/compiler/rigid.py: `RESERVED_KEYS` adds `workflow_state` (item 6); a write to it would move the approval state outside the workflow action, which contracts/tool-api.md already calls output only. Docstring and comment name it.
- contracts/engine-mapping.md: rule 10 names `workflow_state` with the reason; the fix hint adds "or remove this record from the entry"; the decision cites delta 3 items 3, 4, 5 and 14 and delta 5 items 1, 6 and 12 (item 1). Version stays 0.4.0 (unmerged).
- services/blueprint/tests/compiler/test_cmp_rigid_targets.py: one field test for `workflow_state` (item 6) and one parametrised test for `docstatus` on `parent.engineField`, `engineRows[0].engineField` and `asRowsOf.engineField` (item 12), all in production, each asserting the reserved-key message. All four fail with the keys removed from `RESERVED_KEYS`.

## Decisions
- None new; Eldon's line-by-line answers (delta 5) and the Fable check (engine code read at frappe v15.126.0, UNVERIFIED on a bench) are the source.
- Security review (in session, diff only): no High or Medium. `FIELD_NAME` forces lowercase snake case, so no spelling variant of `workflow_state` passes; the adapter always names the workflow field `workflow_state`. Side effect, fail closed: a `via` lookup keyed on `workflow_state` is refused. Still a compile-time gate only; the floor check still trusts the declared `ledgerEffect` (Q-898).

## Tokens or cost
Unknown.

## Next step
- Checks: services/blueprint/tests 4438 passed; evals/tests and contracts/tests 1920 passed, 22 xfailed (scratch venv). Human line-by-line review of this delta still needed (Tier 3). Fable's note: add POS Closing Entry to Q-898's list (not in this PR).
