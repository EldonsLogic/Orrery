# Session log: bpl-047-field-search

Date: 2027-01-01
Author: eldon
Tool and model: Claude Code, Claude Opus 5.6 (sub-agent W101 of the coordinator)
Plan IDs: BPL-047

## Summary
The list of closed fields of the mapping contract came from reading, and a later read found it incomplete. This session makes the search repeatable and closes what it brought up (PR #1248).

## Files touched
- `scripts/check_engine_field_list.py` (new) and its tests: it takes the 1254 switch-like fields on 39 records that a mapping can write from the engine's record types, and fails on a field that is neither closed, nor rigid or reserved, nor open with a reason. Without the source it checks the stored list; with `--source` it compares that list with the pinned engine.
- `contracts/engine-rigid-fields.json` (0.5.0, not merged yet, so the number stays): `switchFields` has 526 fields on 36 records (was 52 on 21); `openFields` (590 fields under 18 reasons) and `searchedFields` are new; the note on links is corrected.
- `services/blueprint/compiler/rigid.py`: the message for a closed field. The checks are the same.
- `services/blueprint/tests/compiler/test_cmp_closed_fields.py` (new): one test for each group of fields, through an entry, a `via` and a module setting, in sandbox and production. They failed before the list changed.
- `contracts/engine-mapping.md` rule 10, `contracts/README.md`, ADR-0199 point 7, the plan row: how the list is made, its numbers, and that no founder has approved the closing of single fields yet.
- Q-1048: a second part, on the closing of single fields. Not decided.

## Open
- The founders' answer to Q-1048, the partner's read of the contract text and the formal approval. A read by another model at the new head.
- `disabled` of a supplier stays open, because the shipped purchasing mapping writes it; the same field of a customer and an item is closed.
- Free text, pictures and links to other records are outside the search. The engine is read from its source, not tried on a running one (UNVERIFIED).

## Next step
- Review of the new head by a model other than the author's.
