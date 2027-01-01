# Session log: bpl-047-mapping-contract-checks

Date: 2026-12-31
Author: eldon
Tool and model: claude-code / opus-5.6
Plan IDs: BPL-047

## Summary
The compiler checks rules 9 and 10 of the engine mapping contract, and its consent section, for every module. Tier 3. No artifact changes. The row stays `doing`.

## Files touched
- `services/blueprint/compiler/writers.py`: new. The writer that a module setting names is checked against the Blueprint's component list and the registry.
- `services/blueprint/compiler/rigid.py`: uses it; the consent flag is no target of a field, a `via` or a setting, on any record. `mapping.py` and `_deps.py`: pass on what the check needs.
- `contracts/engine-rigid-fields.json` 0.4.0: names the records that send data out one by one. `contracts/README.md`: its version.
- `services/blueprint/tests/compiler/test_cmp_mapping_contract.py`: new. `test_cmp_rigid_targets.py`: its module cases now run with the resolved components, as a compile does.

## Decisions
- No contract rule changes, so there is no new ADR: ADR-0121 (Proposed) and rules 8 to 10 hold. `contracts/engine-mapping.md` is as it was. Three sentences that would only clarify it are with the coordinator for the partner's yes; one is needed because rule 10 repeats the names of the list.
- Outside manufacturing, a writer needs a certificate for ledger or tax when its setting reaches a rigid field or a record the list does not know. Manufacturing does not, as an existing test records: each of its steps asks for the team review anyway (engine-adapter.md 9.5).
- The settings of a module that is off have no writer to check (rule 11 lets a mapping keep them). A plan that bills no hours needs no invoicing component.
- An entry without a concept may still use a record that no list names, as before: the sale and purchasing mappings do. That is Q-898 point 1.

## Checked
- Tests first, for sandbox and production, each with a control that passes.
- Before and after, on the same inputs: fixture, template for four countries, contract examples and all module changes, with every mapping, in both environments and for each artifact version. 1,444 results, 281 of them artifacts: all the same, byte for byte, and every refusal word for word.
- The names of the list exist at the tags of the file and at the pinned set (frappe v15.131.0, erpnext v15.129.2, hrms v15.64.8).
- Suites: `services/blueprint/tests/compiler`, `compiler_snapshots`, the mapping and module tests beside them, `contracts/tests`. All pass.

## Not checked
The other suites run on GitHub. No bench run: the behaviour of the engine's records is read from the source.

## Tokens or cost
Unknown.

## Next step
BPL-047: review by another model and the partner's Tier 3 review. What the row still needs is in the pull request.
