# Session log: bpl-047-closed-fields

Date: 2027-01-01
Author: eldon
Tool and model: Claude Code, Claude Opus 5.6 (sub-agent W93 of the coordinator)
Plan IDs: BPL-047

## Summary
The allowed list of the mapping contract closes records and rows. This session closes the fields of allowed records that reach a closed area, and makes the texts say exactly that (PR #1248).

## Files touched
- `contracts/engine-rigid-fields.json` (0.5.0, not merged yet, so the number stays): `switchFields` has 52 fields on 21 records (was 13 on 8). New are the fields that open a payment, the use of an advance, a write-off, a return or credit note, a stock posting by an invoice, a transfer between warehouses or a stock reservation, and further fields for a public page, access, a deferred posting, a valuation rule and a buying check.
- `contracts/engine-mapping.md` rule 10, ADR-0199, the plan row: they say that the allowed list closes records and rows, which fields are closed, and that every other field stays open. The sentence on links is marked as waiting for the partner's yes.
- `contracts/engine-allowed-names.json`: six entries corrected against the pinned source (Purchase Order, Subcontracting Receipt, Purchase Invoice, Sales Invoice, Purchase Receipt, Item).
- `scripts/engine_rigid_text.py`: a name counts as followed only when it is a text field of the record. Four functions have a written reason now.
- Q-1048 for both founders: the approval of a submit and a second posting inside it.
- Merge of main.

## Open
- The partner's read of the contract text and the formal approval. A read by another model at the new head.
- Everything about the engine is read from its source, not tried on a running one (UNVERIFIED).

## Next step
- Review of the new head by a model other than the author's.
