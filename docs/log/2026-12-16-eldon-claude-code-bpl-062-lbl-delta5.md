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
- Security review (Sonnet, different model, diff only): no High or Medium. Every target path (`_targets`, `check_settings`) reaches `RESERVED_KEYS`; `FIELD_NAME` rejects spelling variants; the four new tests assert the reserved-key message at the exact path. Low: `parent`, `name`, `amended_from`, `idx` and `status` are not reserved (existing, follow-up decision for Eldon); only the literal `workflow_state` is reserved, and the Fable check says the adapter always names the workflow field so (UNVERIFIED here). Side effect, fail closed: a `via` lookup keyed on `workflow_state` is refused. Still a compile-time gate only; the floor check still trusts the declared `ledgerEffect` (Q-898).
- Item 1: the citation also names delta 5 (source of the `workflow_state` key), beyond the item's exact text.
- Follow-up on the review Lows (coordinator, findings fixed in the PR): `parent` (would move a row to another document) and `amended_from` (would make a draft the amendment of another document outside the amend action) are reserved, with tests that fail without them. Left open, reason in the `rigid.py` comment and rule 10: `name` (the modules example maps Operation `name`; renaming needs the engine's rename action), `status` (Task status is a certified module setting; submittable records recompute it; the Tool API keeps workflow status fields output only), `idx` (row order only). Other workflow field spellings: the adapter's workflow config fixes the field as `workflow_state` (frappe_backend.py:1496, read here) and `FIELD_NAME` refuses case variants.

- Delta 6 item 5 (Eldon, line-by-line; reasoning in the Fable check, engine source read at frappe v15.126.0, UNVERIFIED on a bench): `owner`, `creation`, `modified`, `modified_by`, `naming_series`, `lft`, `rgt` and `old_parent` are reserved; rule 10 gives each reason. No contract example or library mapping targets any of them. Tests: each key as a field, a `via` key, a row field and a certified setting target, in production; all 32 fail without the keys.

## Tokens or cost
Unknown.

## Next step
- Checks: services/blueprint/tests 4476 passed after delta 6 item 5 (4444, 4438 before); evals/tests and contracts/tests 1920 passed, 22 xfailed (scratch venv). Human line-by-line review of this delta still needed (Tier 3). Fable's note: add POS Closing Entry to Q-898's list (not in this PR).
