# Session log: bpl-047-mapping-contract-fixes

Date: 2026-12-31
Author: eldon
Tool and model: claude-code / opus-5.6
Plan IDs: BPL-047

## Summary
The findings of the second model's review of the mapping contract checks are fixed. Tier 3. No artifact changes. The row stays `doing`.

## Files touched
- `services/blueprint/compiler/writers.py`: when the Blueprint bills nothing and names no invoicing component, a billing setting reaches the two billing selectors or nothing.
- `services/blueprint/compiler/rigid_list.py`: new. Reads the list of engine records, checks its shape and asks for version 0.5.0 or later. `rigid.py` uses it and refuses the list's `switchFields`.
- `contracts/engine-rigid-fields.json` 0.5.0: 308 more names in `engineConfigRecords`, and `switchFields` (10 fields on 6 records).
- `contracts/engine-mapping.md` 0.5.1: clarifying sentences in rules 9 and 10 and in the consent section. `contracts/README.md`: both versions.
- `services/blueprint/tests/compiler/test_cmp_rigid_list.py`: new. `test_cmp_mapping_contract.py`: the billing settings with nothing billed.

## Decisions
- The list was completed from the source of the pinned set (frappe v15.131.0, erpnext v15.129.2, hrms v15.64.8, read 2026-12-31): all 926 record types, the hooks, the scheduled jobs and every call that sends. frappe is the engine's framework, so each of its records is on the list except 23 that hold plain data; the note of the list names them.
- erpnext and hrms records are on the list when they send, when a scheduled job writes other documents from them, when their save changes configuration or access, or when they change records in bulk. No shipped mapping uses one of them.
- Stricter reading taken: a billing setting has no other writer than the invoicing component, so the module's own component does not stand in for it.
- The sentences in `engine-mapping.md` wait for the partner's yes.

## Checked
- Tests first for the billing settings: 30 failed before the change. Each new check, removed on its own in a copy, turns tests red.
- 272 compile results (two Blueprints, every shipped mapping, both environments, four artifact version lists, and the module changes in both directions), 69 of them artifacts: the same on the base, on the reviewed head and now.
- `services/blueprint/tests/compiler`, `compiler_snapshots`, the mapping and module tests beside them, `contracts/tests`: all pass.

## Not checked
No bench run: the behaviour of the engine's records is read from the source. The other suites run on GitHub.

## Tokens or cost
Unknown.

## Next step
BPL-047: a re-review by another model and the partner's Tier 3 review.
