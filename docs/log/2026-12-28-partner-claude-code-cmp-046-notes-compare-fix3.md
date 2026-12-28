# Session log: cmp-046-notes-compare-fix3

Date: 2026-12-28
Author: partner
Tool and model: claude-code / claude-opus-5-5, high effort (fixer); reader afterwards Claude Sonnet 5.5
Plan IDs: CMP-046

## Summary
Fix round 3 of CMP-046 part B (a UAE credit or debit note compared with its original invoice, held back). It closes the open Mediums of Eldon's side's review on #1126 and its Lows 1 to 4, and the two Lows of our last fix-check. Low 5 (users see the English words only) stays until the native review (ADR-0033).
- M1: a credit note gives back, on each account other than VAT it carries an amount on (a fee, freight), with the earlier credit notes on the invoice, no more than the invoice charged on that account, nothing on an account the invoice charged nothing on, and nothing below 0 where the invoice's own amount is below 0 (a discount row). New refusal `uae_note_charge_exceeds_original`, which names the account from the note's own row. A proposal for both founders (ADR-0179 point 3), not decided.
- M2: already closed by fix round 2 (N1); the breakages that undo it turn the tests red.
- M3: the lock test's stand-in takes the real read's arguments; each part of the guard (cancelled or draft, a credit note, a debit note, another company, another customer) has its own case.
- M4: no code. ADR-0179 says money a debit note charged cannot be given back until the accountant answers question 5; the message of the test that holds the signature says so too (its assertion is unchanged).
- Lows: the two refusals that sent a person in a circle now send a debit note to the accountant (English and Arabic, Arabic unreviewed); one ADR sentence each for the unit price, row-wise rounding (read only), notes from before the signature with no link, and the tax-inclusive VAT row; the rounding example corrected.

Nothing changes while the rate file is unsigned or for a company outside the UAE.

## Files touched
- `apps/engine/change_engine/change_engine/print_formats/uae_note_compare.py`: the charge rule; `compare_refusals` also returns the accounts to name; docstring
- `apps/engine/change_engine/change_engine/print_formats/uae_invoice_facts.py`: the refusal names the accounts
- `apps/engine/change_engine/change_engine/i18n/document_labels.json`: one new label, two reworded
- Tests:
  - `test_cmp_046_notes_charges.py` (new, in the CI list): the charge rule, the lock guard, the words
  - `test_cmp_046_notes_compare.py`: the lock test's stand-in
  - `test_cmp_046_notes_posting.py`: the fee case's original now carries the freight it gives back
  - `test_erp_030_label_catalogue.py`: hashes renewed, 150 labels
  - `test_cmp_046_vat_rate_file.py`: the hold message only
- `.github/workflows/tests.yml`: the new test file
- `docs/decisions/ADR-0179-uae-note-lines-against-the-original.md` (Proposed): points 2, 3, 4, 7, 8, Consequences, questions 4, 5, 9, 10, 11
- `docs/compliance/uae-tax-invoice.md`: the part B paragraph

## Decisions
- None taken for the founders. The charge rule is built as the strict reading both sides' reads recommend and is marked as a proposal. A credit note that adds to a charge the invoice carries as an amount above 0 posts as before (outside the review's point); a charge on an account the invoice did not charge is refused either way.

## Tokens or cost
Unknown.

## Next step
- Fix-check by the reader model, then Eldon's line-by-line read (ADR-0031).
- Before any signature: the founders on the charge rule, the accountant's answers (questions 4, 5, 9, 10, 11), a real two-session run on MariaDB and a real engine run.
