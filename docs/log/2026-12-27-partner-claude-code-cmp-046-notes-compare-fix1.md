# Session log: cmp-046-notes-compare-fix1

Date: 2026-12-27
Author: partner
Tool and model: claude-code / claude-opus-5-5, high effort (fixer); round 1 reader Claude Sonnet 5.5
Plan IDs: CMP-046

## Summary
Fix round 1 of CMP-046 part B (a UAE credit or debit note compared with its original invoice, held back). It closes the three Mediums and two Lows of the round 1 read. B1: the original is the only lock the check waits for; earlier notes are found by `return_against` with locking reads that do not wait, so two notes of one customer no longer deadlock by our order of locks, and a lock not had at once or a deadlock says "try again". A credit note must name its invoice. B2: the rounding allowance counts the original and the new note only, once per original line, so it grows neither with lines nor with notes. B3: a note's VAT must be its lines' net amounts times their rates. B4 and B5: ADR-0179 text. The check still does nothing while the rate file is unsigned.

## Files touched
- `apps/engine/change_engine/change_engine/print_formats/uae_note_compare.py`: lock order, earlier-note reads, allowance, VAT amount check; `uae_invoice_facts.py`: docstring of the call
- `i18n/document_labels.json`: two refusal texts (`uae_note_vat_amount_differs`, `uae_note_try_again`), English and Arabic, Arabic unreviewed
- Tests: `test_cmp_046_notes_compare.py`, `test_cmp_046_notes_posting.py` (the fake engine now models a second session's locks and a snapshot), `test_erp_030_label_catalogue.py` (hashes and count only)
- `docs/decisions/ADR-0179-uae-note-lines-against-the-original.md` (Proposed), `docs/compliance/uae-tax-invoice.md` (the part B paragraph)

## Decisions
- None. ADR-0179 stays Proposed; question 9 added for the accountant (may a note's VAT amount be typed).

## Tokens or cost
Unknown.

## Next step
Fix-check of round 1 by the same reader model; then Eldon's line-by-line read (ADR-0031). Before any signature of the rate file: a real two-session run on MariaDB and the accountant's answers.
