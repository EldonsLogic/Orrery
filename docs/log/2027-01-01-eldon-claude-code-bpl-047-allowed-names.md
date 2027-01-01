# Session log: bpl-047-allowed-names

Date: 2027-01-01
Author: eldon
Tool and model: Claude Code, Claude Opus 5.6 (sub-agent W90 of the coordinator)
Plan IDs: BPL-047

## Summary
An engine mapping names only the record types and row types of a reviewed list (PR #1248, ADR-0199 Proposed). Every other name is refused, in every place where a name can stand, in sandbox and in production. The refused lists stay as a second check.

## Files touched
- contracts/engine-allowed-names.json (new, 0.1.0): 42 names with their use, the reason, what needs them, and what a save and a submit do
- contracts/engine-mapping.md: 0.6.0, rule 10 turned round (waits for the partner's yes); contracts/README.md: two rows
- services/blueprint/compiler/allowed_names.py (new) and mapping.py: the check, CMP-MAP-014, before the rigid checks
- services/blueprint/tests/compiler/test_cmp_allowed_names.py (new); test_cmp_mapping_contract.py and test_cmp_rigid_list.py look at the second check without the first
- scripts/engine_allowed_names.py (new) with its tests, and scripts/check_engine_rigid_list.py: the list is compared with the pinned source
- docs/decisions/ADR-0199-a-mapping-names-only-what-a-list-allows.md and INDEX.md, docs/PLAN.md (row BPL-047), services/blueprint/README.md

## Decisions
- ADR-0199 (Proposed). Eldon chose the direction by button on 2027-01-01; the partner's yes is open.
- Of two readings the stricter one holds: a link points at a listed record too; each name has one use; rows stand only in the table field that holds their row type; a field whose value names a record is written by a fixed value only; an operation whose text cannot be read is refused by this check as well.
- Email Campaign stays refused and off the list. One named exception in the tests says so, and fails when a second such record appears or this one is not needed any more.
- Nothing is added for later: HR and payroll, payments, stock moves, pricing rules, tax rules and quotes wait for one reviewed change each.

## Numbers
- 42 names: 30 records, 8 row types, 1 settings record, 3 link targets. 18 entries were read in full, 24 by the lines that write, post, send or delete; the entry says which
- 502 names on `engineConfigRecords`, 521 refused records with the ledger lists; none of the 42 is among them
- 382 compile results (five mappings, four sample plans, the template for four countries, two environments, five artifact version lists, and the module changes in both directions), 161 of them artifacts: the same as on the base of the pull request, byte for byte, every refusal word for word

## Checks
- In the pull request.

## Tokens or cost
Not measured.

## Next step
A review by a different model, the RULES 42 security review, then the partner's yes to the contract sentences and ADR-0199 (BPL-047 stays `doing`).
