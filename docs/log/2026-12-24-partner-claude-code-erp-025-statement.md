# Session log: erp-025-statement

Date: 2026-12-24
Author: partner
Tool and model: claude-code (Claude Opus 5.5, builder; advisor consulted twice)
Plan IDs: ERP-025

## Summary
ERP-025 slice 5: a tenant-branded bilingual customer statement of account that prints only the engine ledger report's own figures (opening, each entry, period total, closing) and refuses, with a stable code, every case it cannot show correctly. Built on top of slice 4 (PR #912, payment receipt).

## Founder decision used
Coordinator's choice under the partner's overnight delegation (2026-12-24): option A, the statement prints only what the engine's ledger report gives (opening balance, each entry, closing balance, in the customer's account currency), no running balance computed by us, and it is refused if the closing balance disagrees with opening plus entries. The partner confirms or changes it in the morning.

## Files touched
- apps/engine/change_engine/change_engine/print_formats/customer_statement.py: new renderer, its locked layout spec and `StatementRefused` with stable codes.
- apps/engine/change_engine/change_engine/i18n/document_labels.json: 18 new `documents` labels after the receipt labels, Arabic unreviewed.
- apps/engine/change_engine/change_engine/tests/test_erp_025_customer_statement.py: new tests, one class per item the coordinator listed.
- apps/engine/change_engine/change_engine/tests/test_erp_030_label_catalogue.py: the two catalogue pins and the key-count comment (92 labels).
- .github/workflows/tests.yml: the new test file added to the ERP-016/ERP-017 step.

## Decisions
- The payload mirrors the engine's General Ledger report (local copy of erpnext 15.129.2, the pinned version): Opening, entries, Total and Closing (Opening + Total) rows, each with debit and credit in the account currency. The report's running balance column is never read.
- Opening, total and closing print as the report's own debit and credit figures. A credit balance shows in the credit column; no sign or Dr/Cr label is derived. The closing row can show both columns, because the report nets only the opening (general_ledger.py L561-582); a single "amount due" figure would be our arithmetic, so it is not printed.
- Checks only, never printed: the period total must equal the sum of the entries on each side, and the closing must equal opening plus total on each side.
- Refused, not filtered: entries of another company, customer or party kind; cancelled entries (`is_cancelled` must be exactly int 0); another currency; dates outside the period or going backwards; unknown document types; negative, empty, float or off-grid amounts; more than 5,000 entries.
- Empty period: one muted "No entries in this period" row; the closing must equal the opening.
- Document types: a closed map from the engine's (voucher_type, voucher_subtype) to our labels (invoice, credit note, debit note, payment, refund, adjustment for any journal). The engine's names are never printed (ADR-0016).
- Personal data: only allow-listed fields print; remarks, `against`, user names and contact details never do. Loading with the reader's rights comes with the wiring slice.
- Long statements: one table, one `<thead>` and no `<tfoot>`, so the balances print once. Repeating the header on each printed page relies on the print engine's default table style; this was not checked in a print engine.
- One receivable account per statement: the header names `account` and every entry must match it (the engine refuses account-currency figures without one account, general_ledger.py L34-35); otherwise an opening netted from a second account in another currency would print as one figure. The account is never printed.
- Free text (document number, party, account, company) follows the ERP-017 email rule: text only, no control, format, bidi or invisible characters, at most 140 characters. This applies #912 review M1 here; the receipt still needs it.
- The locked spec stays in the new module, as for the receipt. Registering it in `document_layout.DOCUMENT_KINDS` comes with the wiring slice.

## Tests
- test_erp_025_customer_statement: 29 OK. ERP-030 (new pins), ERP-016, ERP-037 and both ERP-025 suites together on the final tree: 301 OK.
- Unpatched ERP-030 fails only its 2 label-pin tests; the 12 pinned renders are unchanged.
- Mutation run in a scratch copy: 25 of 25 caught (one added test after a first-run survivor: same net closing with both columns shifted).

## Tokens or cost
Unknown.

## Next step
ERP-025: the partner confirms or changes option A. Then PDF output (slice 6), checking the header repeat and row breaks in the real print engine. Then wiring with the reader's rights (slice 7), after the CMP-046 and BPL-033 builders finish.

## Shared text rule (coordinator 223)
- Files touched: print_formats/customer_statement.py, print_formats/document_text.py (adds `check_party`, `optional_text`, `PARTY_TEXT`, `ADDRESS_TEXT`), print_formats/payment_receipt.py (calls the shared check), tests/test_erp_025_customer_statement.py, tests/test_erp_025_payment_receipt.py (one test).
- After #912's fixed head (1a935cdd5) was merged in: the statement's `_text` now calls `document_text.clean_text`, so the receipt and the statement use one plain-text rule.
- Both party cards (seller, customer) are checked before anything renders: party and address must be mappings, the name is required, and every other field the shared card prints is optional plain text (only missing, None or "" is absent; 0, False, [] and {} are refused). The check and its field list moved to `document_text.check_party`; the receipt calls it too, with the same code and messages. Code `statement_invalid`; the reason names the field, never the value.
- Reasons never echo a caller's value: amounts, dates (own strict YYYY-MM-DD parse after the text rule), currency and unknown document type now give fixed text.
- Tests: statement 36 (29 kept unchanged, 7 new in `TestPlainTextEverywhere`), receipt 35 (1 new: falsy non-text refused), ERP-030 catalogue 12: 83 OK. No existing test or message it checks changed. The statement test file is now 534 lines, over the ~500 guide; splitting it needs a CI step line, outside this task. Mutations in a scratch copy: 15 of 15 caught.

## Fix round 1 (review of head 3d4d7309 by Claude Sonnet 5.5; builder Claude Opus 5.5)
- Correction (L5): the line above "This applies #912 review M1 here; the receipt still needs it" is out of date: the receipt uses the same shared rule since the "Shared text rule" section. Correction (L4): the line above saying the engine refuses account-currency figures "without one account" is wrong; it refuses only when no account is given (general_ledger.py L34) and allows several accounts in one currency (L106-115). The one-account rule here stays.
- H1: `document_layout.py` CSS only: the statement's lines table has `table-layout: fixed` with column widths (20, 44, rest, 40, 40 mm); every lines-table cell wraps anywhere and `.code-col` no longer refuses to wrap; amounts (`.num-col`) still never wrap. Fixed widths for the 8- and 9-column documents were tried and dropped: a 9-digit unit price or a 6-digit discount wrapped mid-number, so those tables keep automatic widths, where amounts keep their room and the description takes the squeeze. Terms, notes and the delivery box wrap too (without them the quotation, order and delivery note still ran off the page). Cards, header values and footer come from #912 (`.party-card, .meta-value, .doc-footer`), not repeated here. The statement's type cell wraps at spaces only (catalogue labels).
- H1, amounts: no statement amount may have more than 12 integer digits (`statement_amount_too_long`), the widest that fits the 40 mm column on one line in Chrome (999,999,999,999.999 fits, 13 digits wrap).
- M1 (coordinator's choice, option A, partner to confirm): the two-sided row is labelled with the engine's own wording "Closing (Opening + Total)". The engine's closing `balance` (its closing debit minus credit, presentation currency) is required, must equal closing debit minus credit in the printed columns (`statement_closing_balance_disagrees`), and prints as "Closing balance" with its sign; above zero "Balance due from the customer", below zero "Credit in the customer's favour", nothing at zero.
- M2: an entry with zero on both sides prints. L1: signed zeros refused. L2 (brief): an entry with both sides filled is refused; such customers can no longer print (the engine can merge two rows into one). L3 (brief): exactly 5,000 entries print. L6: an `is_opening` entry inside the period is refused (fails closed), in the docstring. L7: "مبلغ مسترد" and "إجمالي حركات الفترة", unreviewed.
- Not covered: the review's L3 (cards not tied to the customer id); it changes the payload for the wiring slice, left to the coordinator.
- Chrome A4 prints of every shared-stylesheet document (normal, 140 characters without a space in every text field, widest amount) with #912's CSS line added in a scratch copy: nothing past the page edge, no amount cut. The plain invoice (own stylesheet) still has the card fault; not fixed here.
- Tests: statement 46, all print-format test files 570 OK (3 skipped); the same set on a scratch merge with #912's round 2 (conflicts resolved as in the result) 583 OK. Mutations in a scratch copy: 19 of 19 caught.
- Not fixed: a 28-digit amount on a quotation, order or invoice still widens the table past the page (pre-existing); it needs an amount ceiling in `branded_documents.py`, outside this slice.

## Fix round 2 (Eldon's line-by-line of 3d4d7309 and our check of 9cc3b79e; builder Claude Opus 5.5)
- Item 15 (coordinator's choice under the partner's overnight delegation: Eldon's proposal, the stricter option). The last line is a new top-level payload field `ledger_balance_on_to_date`: the engine's `get_balance_on` (erpnext 15.129.2 `accounts/utils.py` L181-307) for the account, `to_date`, the customer and the company, in account currency, debit minus credit (L292-295). It is no longer the report's closing-row `balance` (that field is now ignored). It must still equal closing debit minus closing credit (`statement_closing_balance_disagrees`). Eldon's foreign-currency case (true 51.00, report opening 49.00 or on the credit side) is a refused test. One last line always prints: "Amount you owe" above zero, "Credit in your favour" below zero, "Nothing owed" at zero; the figure prints unsigned beside each (0.00 at zero), because the label carries the direction and a minus beside "in your favour" would read as a double negative. Three new labels replace `closing_balance`, `balance_due_from_customer` and `balance_in_customer_favour`, Arabic not reviewed by a native reader.
- Change 1: the ceiling code is now `statement_amount_invalid` (Eldon's code). Chrome to A4: document numbers of 35, 52, 60 and 140 characters with 12-digit SAR and KWD amounts in both columns, and with the normal amounts: every amount on one line and whole (pdftotext and a cell-overflow probe), nothing past the page.
- Change 2: the module docstring lists the caller's duties (exact decimals and YYYY-MM-DD with a rounding-noise refusal; `account_currency` from the ledger entry, because the report overwrites it, L137 and L638; `ignore_err`, L254-264; cards of the rows' own company and party; `get_balance_on` arguments never None, a ledger account, float conversion, 0.0 before any fiscal year, system precision rounding). "The partner confirms or changes it in the morning" is replaced by the decision as it stands.
- Change 3: `verify_customer_statement_layout` now also refuses a page whose five headings are not the locked ones in order in both languages, whose title is not "كشف حساب" and "Statement of Account", or that does not end with exactly one locked last line. Tests for the headings, the visible title and a finished page with a replaced label.
- Change 4: `statement_title` is a locked header label. Change 5: a voucher type or subtype that is not text is refused with `statement_document_type_unsupported`.
- Our Low: one CSS line, `tr.last-line { break-before: avoid; }` for the statement only. Chrome: with 15 entries the last line stood alone on page 2; with the line the closing row moves with it. The six shared-stylesheet render pins moved (the stylesheet is embedded in each page); the six documents print pixel-identical with and without the line.
- Left for the PDF slice: the customer name and page number on later pages, a closing row alone on page 2 after many entries (the header repeat).
- Tests at the final tree: statement 57, with the ERP-030 catalogue 69 OK; all 11 print-format test files 594 OK, 3 skipped. Breaks in a scratch copy: 18 of 18 caught after one added case (a last line that is not the final row), plus 2 docstring breaks caught. ERPNext pin v15.129.2 per apps/engine/README.md, the version of the copy read (commit match UNVERIFIED).
