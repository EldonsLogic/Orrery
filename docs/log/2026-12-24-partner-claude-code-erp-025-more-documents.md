# Session log: erp-025-more-documents

Date: 2026-12-24
Author: partner
Tool and model: claude-code (Claude Opus 5.5, builder; advisor consulted)
Plan IDs: ERP-025

## Summary
ERP-025 slice 4: a tenant-branded bilingual payment receipt that prints one posted incoming customer payment as the record states it, and refuses with a stable code every case it cannot show correctly.

## Where the row stands (checked on main 413588350)
- Built before: quotation and purchase order (ERP-016), delivery note (slices 1-3: #722, #839, #851).
- Built here: payment receipt.
- Missing: customer statement of account (waits on a founder decision: currency, which entries, opening balance, and whether a running balance may print at all under ADR-0031), PDF output for the branded documents, wiring to engine records and company settings with the reader's own rights.

## Files touched
- apps/engine/change_engine/change_engine/print_formats/payment_receipt.py: new renderer, its locked layout spec and `PaymentReceiptRefused` with stable codes.
- apps/engine/change_engine/change_engine/i18n/document_labels.json: 8 new `documents` labels, Arabic unreviewed (`reviewed: false`).
- apps/engine/change_engine/change_engine/tests/test_erp_025_payment_receipt.py: new tests (written first).

## Decisions
- Receipt scope mirrors the ERP-017 receipt email: amount, currency, method, reference; no invoice allocations or balances (Q-840, Q-843 open).
- Refused, each with its own code: not posted (docstatus not exactly 1), not an incoming payment, payer not a customer, currency conversion, received amount not equal to paid amount, deductions, taxes, difference amount, amount not positive, unknown currency, amount off the currency grid, missing or malformed fields.
- Arabic title "سند قبض" (receipt voucher) instead of the email's "إيصال دفع", to keep clear of the Egyptian tax e-receipt wording (Q-741, Q-790). Unreviewed; the native reader decides.
- The "not a tax invoice" note has no legal source cited; it states a fact about the document, UNVERIFIED as a legal requirement.
- Files outside this slice's list (document_layout.py registry, print_formats/__init__.py export, tests.yml CI step, ERP-030 catalogue hash pins) are not edited; the exact changes are in the builder's result for the coordinator.

## Tests
- test_erp_025_payment_receipt 19 OK; ERP-030 (new pins), ERP-016 and ERP-037 253 OK; final tree ERP-030 plus ERP-025 31 OK.
- Mutation run in a scratch copy: 16 of 16 breaks caught (list in the PR text).

## Tokens or cost
Unknown.

## Next step
ERP-025: the statement once its founder card is answered; then PDF output; then wiring after the CMP-046 and BPL-033 builders finish.

## Coordinator's additions (coordinator 221, Claude Opus 5.6)
- The two needed edits outside the builder's files are made as written in the result: the three catalogue hash pins in `test_erp_030_label_catalogue.py` (66 labels plus the 8 receipt labels) and the new test file in the tests.yml step for branded templates.
- Not made: the optional registry entry and export (they come with the wiring slice).
