# Session log: erp-025-invoice-card-rights

Date: 2026-12-24
Author: partner
Tool and model: claude-code (Claude Opus 5.5, builder for coordinator 243)
Plan IDs: ERP-025

## Summary
ERP-025 slice 8a: the tax invoice adapter now reads the invoice, the company, the customer and both addresses only with the signed-in user's rights. Anything the user may not read is refused with a stable code; nothing is left out, and a permitted user's print is byte for byte the same as before.

## Files touched
- `apps/engine/change_engine/change_engine/print_formats/bilingual_tax_invoice.py`: `InvoiceReadRefused` (codes `invoice_not_available`, `invoice_field_not_readable`); `_reading_user`, `_readable` (read right per record, engine errors refuse), `_ReadableRecord` (a read-only view of a record that refuses only when a hidden, filled field is actually read; rows follow the parent's levels), `_readable_invoice`. `_load_doc_safe` checks rights and refuses a missing or unreadable linked record, and drops the "not found" message the lookup queued (earlier messages stay). Both `render_frappe_sales_invoice_html` (which also hands the record to the UAE print) and `sales_invoice_to_zatca_dict` check the user and the invoice first when the engine is there. The old neutral-only "company could not be loaded" branch is gone: the refusal now covers every mode.
- `apps/engine/change_engine/change_engine/print_formats/document_reader.py`: header duty 7 says what is true now.
- `apps/engine/change_engine/change_engine/tests/test_erp_007_bilingual_tax_invoice.py`: new class `TestInvoiceRecordsReadWithTheUsersRights` (8 tests, byte pins from base 4dc65d44). The two older engine fakes get a user and a permission check.
- `apps/engine/change_engine/change_engine/tests/test_cmp_046_uae_tax_invoice.py`, `tests/test_erp_037_review_lows.py`: engine fakes get a user, a permission check and a blank customer record; the PR 678 L1 test now expects the refusal in every mode.

## Decisions
- Refuse, never leave out. A buyer without a tax number and address prints as a simplified invoice, and a hidden company country moves the print off the Saudi layout, so a left-out card changes what the invoice says.
- Field levels: the print is refused only when it actually reads a hidden field that holds a value. Hidden fields it never reads, and hidden blank ones, change nothing, and the invoice record is not changed. Administrator is exempt, as in the engine's own rule.
- Not found and not allowed give the same code and leave no message behind.
- Open gap: a queued email renders its print attachment when it is sent, in the mail job, which runs as Administrator. A user who may email an invoice but not read its cards would still send the full print. This is slice 8b.

## Tests
- Offline (pydantic 2 venv): test_erp_007 48 OK, test_cmp_046 100 OK, test_cmp_005 32 OK, test_erp_016 + test_erp_037 + test_erp_025_document_reader 300 OK.
- New tests against the base code: they fail or error. 14 one-line breaks of the new checks: 14 caught.
- Stock field levels: none of the 18 doctypes reached from Sales Invoice, Company, Customer and Address (with their child tables) has a field above level 0. Scanned in a local engine source tree, not proven to be the pinned version.

## Next step
Slice 8b (ERP-025): render queued email print attachments as the sending user, or refuse them; a bench run with a restricted user (the real Address permission hook and real field levels); catalogue text for the two new codes.
