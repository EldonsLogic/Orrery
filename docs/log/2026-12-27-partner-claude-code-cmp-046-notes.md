# Session log: cmp-046-notes

Date: 2026-12-27
Author: partner
Tool and model: claude-code, Claude Opus 5.5 (builder for coordinator 327)
Plan IDs: CMP-046

## Summary
A UAE credit or debit note now gets the invoice's VAT account, VAT row and rate checks at posting once the rate pin says signed. The checks are read on the original invoice's date of supply, and four new reasons refuse a note whose original cannot be used. While the files are unsigned, and for other countries, nothing changes.

## Files touched
- `print_formats/uae_invoice_facts.py`: `note_supply_day`, a read-only date view, and the note path in `check_before_posting`.
- `i18n/document_labels.json`: four new labels; the Arabic waits for the native reader (ADR-0033).
- `tests/test_cmp_046_notes_posting.py` (new). Turned old pins in `test_cmp_046_vat_rate_print.py` and `test_cmp_046_fee_words.py`. The catalogue hashes in `test_erp_030_label_catalogue.py` updated.
- `docs/decisions/ADR-0178-uae-notes-vat-check-at-posting.md` (Proposed). `docs/compliance/uae-tax-invoice.md`, two places.

## Checks
- 20 test files (the touched ones, their importers, and every user of the label catalogue): 869 passed. 15 skipped: 14 need the real engine bench, 1 needs a PDF backend.
- 20 one-line breakages, each turning a test red. Ruff is clean on the new test file.

## Open
- UNVERIFIED: that a note's rate and VAT account are those of the original's date of supply. For the accountant and the lawyer (ADR-0178).
- Once signed, a credit note made from a goods return names no original and is refused (ADR-0178, option E).
- Not checked: whether the engine limits who may tick the debit-note box.
