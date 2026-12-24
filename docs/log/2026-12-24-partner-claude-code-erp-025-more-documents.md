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

## Fix round 1 (review of head 161a5d2eb by Claude Sonnet 5.5; builder Claude Opus 5.5)
- M1: new `print_formats/document_text.py` with `clean_text(where, value, max_len=140)` and `DocumentTextError`: the customer statement's `_text` rule, with the ERP-017 email character set imported from `branded_emails.py` (text only, not blank; refuses Cc, Cf, Cs, Co, Cn, Zl, Zp and the other invisible characters; zero-width joiners refused too; length cap; the reason names the field, never the value). The receipt runs it on the number, method, reference, both dates and every text field of both party cards (name, name_ar, vat_number, cr_number, buyer_id_type, buyer_id_value and the 9 address fields the shared card prints) before the shared card renders; the shared card itself is unchanged. Code `receipt_invalid`.
- Optional text: only a missing key, None or "" prints a dash; whitespace only, a bool, a number, a list or a dict is refused.
- M2: new tests put `<script>`, `"><img src=//x`, U+202E, U+200B, a dict, a list, a bool, numbers, whitespace and 5,000 characters into every field, checked against the layout verifier.
- L2: `site_today` is a required keyword argument (no neighbour takes a date; the email module leaves the check to its caller). A missing one is a TypeError; None, text or a datetime is refused with `receipt_site_today_required`; a payment dated after it with `receipt_date_in_future`. A later bank reference date still prints (post-dated cheque).
- L1, L3: docstring corrected (the verifier checks the `dir` and `lang` attributes only; override characters are refused by the text rule) and the wiring duties listed (customer card is the record's party; where `site_today` comes from). Refusal reasons for currency and amount no longer carry the caller's value.
- L4 (shared `_to_dec` accepts `"1_000"`, `"+5"`, Arabic-Indic digits): left as is, named as a follow-up.
- Tests: receipt 34, with ERP-030 catalogue and ERP-017 emails and reminder 113 OK. Mutation run: 21 of 21 caught, including both survivors of the review. The statement's tests (29) pass with its `_text` replaced by the helper in a scratch copy.
- Checks: check_docs 0 errors, scan_secrets 0 hits, hygiene OK, plan independence OK.

## Fix round 2 (Eldon's line-by-line at 161a5d2eb and the re-check at 1a935cdd; builder Claude Opus 5.5)
- Correction: the Decisions line above that names Q-840 and Q-843 for "no invoice allocations or balances" is wrong; those two questions are about credit-note refunds and payment approval rules. The receipt leaves allocations and balances out by its own scope, not because of an open question. The module docstring no longer names them.
- Item 10 (High): method and reference print with a `<wbr/>` after every 20 characters; each piece is escaped first, so a break never falls inside an escaped character, and never between a letter and its combining mark. The layout verifier is unchanged (`wbr` was already a known void element).
- Item 7 (Medium): `deductions`, `taxes`, `total_taxes_and_charges` and `difference_amount` must be present and not None, otherwise `receipt_invalid`. A posted record read whole carries the tables as lists and the currency fields as numbers (0 when unused); UNVERIFIED in a real record until wiring, so None is refused.
- Item 5 (Low): `payment_receipt_title` locked in the header, `payment_reference` and `reference_date` in the payment block. An empty reference still prints its label with a dash, so the lock holds.
- Item 3 (Low): caller duties added (the payment's own company as `seller`, amounts as Decimal or text) and that method and reference print in addition to what the email shows.
- #919 review H1 on the receipt: one CSS rule, `.party-card, .meta-value, .doc-footer { overflow-wrap: anywhere; }`. Normal quotation, order, delivery note, branded and plain invoice print pixel-identical in Chrome before and after; the six render hash pins of the documents on the shared stylesheet are renewed in the ERP-030 catalogue test (the plain invoice pins do not move).
- Chrome A4 prints: Eldon's 8 cases (95 W, 140 A, 140 W, 140 Arabic letters, in the reference and in the method) each fit one page with 11,500.00 SAR whole; 140 characters in every text field at once wrap inside the cards over 5 pages with the amount whole and nothing past the page edge.
- Tests: receipt 50, and every test file that imports the print formats (536 tests, 3 skipped) OK. Mutation run in a scratch copy: 11 of 11 caught.

## Fix round 3 (Eldon's delta review at ead260b7, D9 and the Low kept open; builder Claude Opus 5.5)
- D9 (Medium): `document_text.clean_text` refuses more than `MAX_MARKS = 4` combining marks in a row (categories Mn, Mc, Me), before the length check, with "<field> has more than 4 combining marks in a row". Such a row gets no break point, and 60 times U+0BCC in the reference pushed 11,500.00 SAR off the page (reproduced in Chrome at ead260b7). Measured runs in real text: fully vocalised Arabic 2, Thai 2, Devanagari 3, pointed Hebrew 3, a Quranic shadda with fatha, dagger alif and madda 4; all still print. On this branch only the receipt calls `clean_text` (invoice, delivery note, quotation and emails do not; the emails have no mark limit, docstrings say so).
- D9 (Low): `_breakable` puts a `<wbr/>` after every 20 characters without a space; the count starts again after each space (only U+0020: a no-break space joins words, tab and line breaks are already refused). Each character is escaped on its own after any break point, so a break never falls inside an escaped character, and never before a combining mark. "تحويل بنكي من حساب الشركة لدى مصرف الراجحي فرع العليا" now prints with no break point.
- Low kept open at 1a935cdd: "" in any of the four money fields is refused with `receipt_invalid` (it was `receipt_difference_unsupported` or `receipt_taxes_unsupported`).
- Tests: receipt and ERP-030 catalogue 66; every test file that imports the print formats 541 passed, 11 skipped. No render pin moved. Mutation run in a scratch copy: 6 of 6 caught.
- Chrome screenshot (900 px viewport, not an A4 print): at ead260b7, 60 times U+0BCC cuts the amount; at the new head 140 characters with 4 marks on every letter wrap inside the reference cell with 11,500.00 SAR whole.
- Limit: a single word longer than 20 characters (marks counted) still gets a break point inside it.
