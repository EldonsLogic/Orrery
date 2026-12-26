# Session log: cmp-046-second-tax-row-fee-words

Date: 2026-12-26
Author: partner
Tool and model: claude-code / Claude Opus 5.5 (implementation sub-agent of the coordinator; advisor called)
Plan IDs: CMP-046

## Summary
On #1049 (head ac8bb3e07): merged the card 15 change of #1027 (a second tax row on another account of type Tax, or on one whose type cannot be read, refused at posting once both UAE VAT files are signed; log `2026-12-26-partner-claude-code-cmp-046-second-tax-row.md`).

- Conflicts resolved: imports, `rate_refusals` (a typed row still returns its one code first, `uae_tax_row_typed_beside_vat` beside a right VAT row; then a wrong rate and the second-row code together), docstrings, `__all__`, the posting paragraph of `uae-tax-invoice.md` (the new check is the fifth), label hashes and the key hash in `test_erp_030_label_catalogue.py` (128 "documents" labels).
- One expectation turned on purpose: `test_cmp_046_fee_words.py` row 17, a share or per-piece row on a Tax account beside the VAT row is still not typed, and is now refused once signed (`uae_tax_row_on_other_tax_account`), as the partner's answer to card 15 (2026-12-26, "go on, proceed with the recommendations"; recommended option A) asks.
- `uae-tax-invoice.md` "Open for the accountant": the new refusal is the fourth that says to enter a fee as an invoice line.

## Files touched
- Merge of the #1027 change: `print_formats/uae_vat_account.py`, `print_formats/uae_invoice_facts.py`, `i18n/document_labels.json`, `tests/test_cmp_046_vat_rate_print.py`, `tests/test_erp_030_label_catalogue.py`, `docs/compliance/uae-tax-invoice.md`, the #1027 log.
- `tests/test_cmp_046_fee_words.py` (one expectation).

## Tests
- CMP-046 files: 241 OK (239 at the base). `test_erp_030_label_catalogue.py`: 12 OK, as at the base. No bench.

## Decisions
- None new. ADR-0148 not changed here.
- Text round (same day, later): the #1027 text round merged in; ADR-0148 line 77 (excise) and the "V: B" consequence say what this branch does (a blank type still posts here, as in its code); no code changed. Second merge: the "V: B" consequence and `uae-tax-invoice.md` "Known limit" follow card 15 and item 3 (blank type kept as posting).
- Text round, after the code review: ADR-0148 names `uae_tax_row_on_other_tax_account` in the four-states table ("Both") and as the fourth "enter it as an invoice line" refusal under "Open for the accountant".

## Tokens or cost
Unknown.

## Next step
- The own-account slice on #1059: blank types counted, rows named, a draft sentence. Review by a different model.
