# Session log: cmp-046-uae-vat-account

Date: 2026-12-24
Author: partner
Tool and model: claude-code (Claude Opus 5.5, builder for coordinator 253)
Plan IDs: CMP-046

## Summary
CMP-046 slice 3c: the VAT of a UAE invoice is read from the tax row on the company's VAT output account, which the accountant names in a small signed file (the partner's answer R = A, 2026-12-24), plus the open findings of the #975 and #976 fix-checks.

## Files touched
- `apps/engine/compliance/uae/vat_output_account.json`: new, draft and unsigned; names account number 2210 (an UNVERIFIED proposal copied from the Saudi draft chart), account type Tax, root type Liability.
- `print_formats/uae_vat_account.py`: new reader of that file (strict, pinned by version and SHA-256, accountant sign-off), the company's account by number, type and root type inside the company, and each line's rate from the VAT row (`item_tax_rate` under the account's key, else the row's rate).
- `print_formats/uae_invoice_routing.py`: the print reads line rates from the VAT account; refuses no named account, no such account in the company's books, tax but no VAT row, two VAT rows; the VAT row's posted amount must equal the invoice's total tax (print only). While the account is not resolved, line treatments and rates are not judged.
- `print_formats/uae_invoice_facts.py`: `unreadable_line_rates` refuses a repeated key and an overflow after the divide by 100, and no longer refuses different values under different accounts; posting checks the VAT account once both files are signed (Q = A kept).
- `print_formats/bilingual_tax_invoice.py`: a UAE company's unreadable line rates are refused before the shared adapter.
- `i18n/document_labels.json`: four labels (Arabic not yet reviewed by a native reader); `test_erp_030_label_catalogue.py` pins renewed.
- Tests: `test_cmp_046_vat_rate_file.py`, `test_cmp_046_vat_rate_print.py`, `test_cmp_046_uae_tax_invoice.py` (fixtures).
- `docs/compliance/uae-tax-invoice.md`, AE pack `evidence.json` (blockedBy).

## Decisions
- None new. Identity of the account: account number within the company (engine 15.129.2 refuses duplicates), not the engine's UAE VAT Settings (one untyped list per company, which its VAT 201 report matches against both sales and purchase tax rows) and never the name text.

## Tests and checks
- CMP-046 print and file tests 52 OK; UAE invoice, facts and reserved fields 151 OK; ERP-007 and the label catalogue 60 OK (1 skipped); AE and SA packs and shared pack checks 50 OK.
- New tests red against the old router, facts and adapter (10 failures; most of the 22 errors are the new argument of `rate_refusals`). The tests were written after the code, then checked this way.
- 22 one-line breaks across two scratch runs, all caught after 4 survivors of the first run led to stronger tests. Scratch copies deleted.
- Five repo check scripts OK. Not run: CI, any bench, the full country-pack suite.

## Tokens or cost
Unknown.

## Next step
Coordinator commits and opens the PR on base `cmp-046-uae-vat-print`; the accountant names the account and signs both files (ADR-0031 condition 3). CMP-046.
