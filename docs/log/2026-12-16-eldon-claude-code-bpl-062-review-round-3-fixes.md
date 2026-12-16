# Session log: bpl-062-review-round-3-fixes

Date: 2026-12-16
Author: eldon
Tool and model: claude-code (Opus worker)
Plan IDs: BPL-062

## Summary
Two line-by-line findings on PR #747 fixed: the compiler's setting-path check now matches engine-mapping.md rule 9, and CRM Note as a row of Lead and Opportunity lives in the rigid list instead of two code copies.

## Files touched
- services/blueprint/compiler/rigid.py: `setting_exists` needs `<module>.<key>` and refuses `component`, `entities`, `roles` and `provenance` as the key (before, `crm`, `crm.entities`, `crm.entities.opportunity` and `manufacturing.component` passed); `EXTRA_ROWS` removed, a row label is known when the list names it under the record.
- contracts/engine-rigid-fields.json: `CRM Note` added to the `rows` of Lead and Opportunity (empty group; its own fields stay under its record entry). No shape change, version unchanged.
- services/blueprint/tests/test_engine_mapping_modules.py: oracle reads the CRM Note rows from the list; its `EXTRA_ROWS` copy removed.
- services/blueprint/tests/compiler/test_cmp_rigid_targets.py: six non-setting paths refused by `setting_exists`, one refused through the compile (CMP-MAP-011), and a test that the CRM Note rows come from the list. All eight failed before the fix.

## Tests
services/blueprint/tests 4195 passed; contracts/tests 1309 passed; evals/tests/test_e2e_rehearsal.py 23 passed (Python 3.12, pinned pytest and jsonschema). No snapshot changed.

## Decisions
- `provenance` counts as a non-setting key too: it is element metadata, not a module setting.

## Tokens or cost
Not measured.

## Next step
Re-review of PR #747 (BPL-062). The example oracle `_setting_exists` in test_engine_mapping_modules.py is still as loose as the old compiler check; it only checks that the examples' settings exist, so it was left alone.
