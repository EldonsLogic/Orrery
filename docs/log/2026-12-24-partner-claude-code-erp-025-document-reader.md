# Session log: erp-025-document-reader

Date: 2026-12-24
Author: partner
Tool and model: claude-code (Claude Opus 5.5), builder for coordinators 232 and 233
Plan IDs: ERP-025

## Summary
ERP-025 slice 6: one shared reader reads a payment receipt or a customer statement from engine records as the asking user and renders it as HTML or as an A4 PDF; later statement pages carry the customer's name and a page number. Stacked on #919.

## Files touched
- `apps/engine/change_engine/change_engine/print_formats/document_reader.py`: new. `render_document_for_user(kind, request)` and `render_document_pdf(html)`; the closing figure's check is `_ledger_balance`, guarded by `_no_rows_hidden`.
- `print_formats/customer_statement.py`: the last-line text reworded (fix round 1; the printed last line is our own ledger sum, printed only when it equals the report's closing row); the customer's name as a first `<thead>` row (print engines repeat it on every page).
- `print_formats/document_layout.py`: statement only: rows never split across pages (fix round 1), balance rows never start a page, a named page with a digits-only page number (`counter(page) / counter(pages)`, left to right), style of the name row.
- `tests/test_erp_025_document_reader.py`: new offline suite (stand-in engine module).
- `tests/test_erp_025_document_reader_real_bench.py`: new bench suite (restricted users, real report, PDF).
- `tests/test_erp_025_customer_statement.py` (fix round 1): the docstring pin follows the reworded last-line text.
- `tests/test_erp_030_label_catalogue.py`: six render pins recomputed. CSS only: no label changed; the label hashes are untouched.
- `.github/workflows/tests.yml`: the offline suite added to the ERP-025 line; the bench file named in the live-only comment list.

## How the other documents reach their renderer (found on this branch)
- Tax invoice: only through its installed Jinja print format (`hooks.py` jinja method). The route guard and the gateway both refuse the print routes, so no customer reaches it today. Its adapter loads Company, Customer and Address with `get_doc` and no permission check (`_load_doc_safe`); the invoice wiring must close that.
- Quote, purchase order, delivery note: no reader at all (ERP-037 docstring says the same).

## Decisions
- No founder decision used or needed. Branding is neutral: the engine has no per-company branding source. The other documents only take branding as a caller argument, and ADR-0014 puts branding in a per-tenant `branding` section of the Blueprint, not in the engine. So nothing here can print another company's branding; where slice 7 reads it is an open question for the coordinator.
- PDF: WeasyPrint 70.0 is in the engine image (checked inside the image of 2026-12-24 with frappe 15.131.0 and erpnext 15.129.2; the bench image of six days earlier has the same version). It is a pinned dependency of the engine itself (`WeasyPrint==70.0` in frappe's pyproject; `pip show`: required by frappe), so it stays as long as the engine pin does. wkhtmltopdf 0.12.6.1 is there too but has no page-margin boxes and its name is an invisibility marker. Chromium (chromium-headless-shell 156) is not used: the engine's PDF generator option lists only wkhtmltopdf, and this path needs neither, so INF-006 can remove Chromium as far as this PDF is concerned.

- The closing figure (coordinator 233): the first version called the engine's `get_balance_on`, and `scripts/check_engine_app_imports.py` refused it (ADR-0080 point 2: imports of erpnext or hrms in engine apps "are allowed only in tests and proofs"). It is now the database's own sum of the ledger entries (account, Customer, customer, company, posting date up to the end date, not cancelled; debit minus credit in account currency), one permission-aware framework list call per side as the session user. Compared row by row with the engine's function: both count opening entries, period closing entries, every finance book and every cost centre (cost centre is filtered there only for profit and loss accounts), and both leave out cancelled and later entries. The engine rounds each row and returns 0 before every fiscal year; our exact sum of the real entries only removes refusals those could cause (off-grid sums are still refused). The list call applies User Permissions, which the engine's raw query does not: that is the one difference that could let a short ledger print, so a user whose limits could hide an entry is refused first (`statement_rows_may_be_hidden`), because the report applies the same limits and the two would then agree on a short ledger. The cost-centre refusal is gone: no called function reads the request any more. The report runner `frappe.desk.query_report.run` is framework code and stays.

## Bench runs (local, compose project erp025s6, image of the real-bench script from six days ago, frappe 15.131.0, erpnext 15.129.2)
- Run 1: 5 of 8 passed. Found: the page number printed "2 / 1" (right-to-left inherited by the page margin box), WeasyPrint's refused-URL error is a BaseException (now turned into `document_pdf_fetch_refused`), and my own test expected 1,000.10 where the engine rounds the invoice total to 1,000.00 (the statement printed the ledger's 1,000.00 and 599.95, correctly).
- Run 2: 7 of 8. With 40 entries the footer alone went to page 3, which then had no customer name. Fixed: the statement footer never starts a page either.
- Runs 3 and 4 (run 4 after adding the ledger-entry read right and loading the cards before amounts): 8 of 8 each (receipt and statement for a restricted accounts user; one answer for not found, a user without the role, a user of the other company, a wrong company and Guest; draft and cancelled receipt refused; PDF A4 with Arabic text and embedded fonts; file, http and https refused; 18 and 40 entries: every page carries the name and "n / N", the last page holds the last entry with the totals). Stack, volumes and network removed after each run.
- Run 5 (after the ledger-sum change): 10 of 10. Test 09 compares our sum with the engine's own `get_balance_on` (imported in the test only) on the posting day (599.95) and the day before (0.00) as the restricted user; test 10 adds a Cost Center User Permission, sees `statement_rows_may_be_hidden`, removes it and prints again. Stack, volumes, network and image tag removed.

## Tests
- Offline, every suite that loads the shared stylesheet: document reader 47 (38 before the ledger-sum change), statement 61, receipt 60, ERP-016 213, ERP-037 review lows 28, ERP-017 emails 53, payment reminder 14, ERP-007 tax invoice 40 (1 skipped), CMP-046 UAE 100, label catalogue 12: 628 OK after the change (619 before).
- Pins are CSS only: HEAD's stylesheet with HEAD's pins passes the catalogue test (12 OK) on a scratch copy of this tree.
- PDF looked at: receipt and the 40-entry statement rendered in the headless image, turned into pictures: Arabic letters join, page 3 shows the name row, the last entry with the totals, and 3 / 3.
- 45 one-line breaks after the ledger-sum change: 45 caught (each sum filter, the end-date operator, the sides, its error and shape checks, off-grid sums, each part of the limits check; one break of a dead line survived and the line was removed). Before it, 26 one-line breaks of the new checks in a scratch copy: 26 caught (the ledger-entry read right, its list error and the card order too; each permission check, company compare, extra keys, noise tolerance, signed zero, Consolidated filter, report shape, unreadable entry, entry company source, Guest, cost centre, PDF protocols and fatal errors, receivable check, engine error text, the three CSS rules, the name row and its escaping).
- Docs 0 errors, secrets 0, hygiene OK, plan independence OK. After the ledger-sum change, every applicable pre-commit check one at a time: engine-app imports OK, no engine imports OK, secrets 0, hygiene OK, commit message OK, whitespace, end of file, YAML and private key clean on the changed files.
- Not checked: GitHub CI; a permission-query hook on ledger entries (none is registered today in the engine or our app) would hide entries from both the sum and the report and is not covered by the limits check (closed in fix round 1: a hook on ledger entries or a permission-query Server Script for them is now refused; Server Scripts being enabled is not by itself a reason to refuse); a native Arabic read; the page number and the name row in any print engine but WeasyPrint.

## Fix round 1 of #939 (coordinator 235; review by Claude Sonnet 5.5 at e16e80d5)
- High, bench red (test_09, test_10 printed 199.90 instead of 599.95): proven on the bench. With the immutable ledger on (tenant provisioning turns it on for every site; in CI an earlier module had), test_05's cancel left the copied 400.05 payment's ledger entry live on its own date and booked a live reversal on the cancel date (erpnext `general_ledger.py` L739-741, L782-787, L822-823, read in the engine image). The bench module now turns the immutable ledger on and reads it back, test_05 has its own customer, and test_05 asserts both live rows (original on the posting date, reversal today). 599.95 stays the independent anchor.
- 1b: first built as a refusal (coordinator's overnight choice); withdrawn after Eldon's review (item 14, test 11): a statement with a payment cancelled today now prints in date order. What the row that takes back a cancelled document is called is his open item 21.
- Medium, page break split a row: `.lines-table tr { break-inside: avoid; }` for the statement. The six render pins differ from the old ones only by that one CSS line (removing it from each rendered page gives the old hash). Bench test_08 checks every seam at 18, 40, 41, 70 and 100 entries: on each page the counts of numbers, dates and type labels are equal, and each number is on exactly one page; without the rule every count from 18 up fails.
- Medium, hidden-rows guard: replaced by Eldon's item 16 (below).
- Medium, size: more report entries than `MAX_ENTRIES` (5,000) are refused right after the report, before the entries' own reads. A PDF holds at most `PDF_MAX_STATEMENT_ENTRIES` = 1,000 entries (rows of the lines table counted; record text is escaped so it cannot add a row). Measured in the engine image: 1,000 entries 15.1 s, 256 MB peak. The time-limited worker stays for slice 7.
- Medium, wording: replaced by Eldon's items 4 and 5 (below); the printed last line stays our ledger sum, compared with the engine's closing row.
- Lows: (a) after lookup the account's and customer's own record names are used everywhere (a case variant now prints the record's statement); (b) any other lookup error gives the one answer, without its text (a separate code could tell an existing record from a missing one); (c) no producer name in the PDF (finisher); (d) the offline stand-in returns only the fields asked for.
- Tests, checks and the first two bench runs of this round were superseded by the runs below.

## Eldon's line-by-line review of #939 (CHANGES_REQUESTED at e16e80d5), built in the same push
- 51 (44, 48, 52): bench module turns the immutable ledger on, reads it back and puts the old value back at the end; test_05 has its own customer and a fiscal year for today; 599.95 kept; test_11 (own customer: invoice, payment, second invoice, payment cancelled today) prints up to today in date order, last line equal to `get_balance_on` (700.00).
- 14: `_report_rows` puts the entries in date order (stable within a day).
- 22: `render_document_for_user` clears the engine's messages in `finally`; bench tests 02 and 04 expect an empty message log after each refusal.
- 3: `.lines-table tr { break-inside: avoid; }`; 2: a `<colgroup>` of five columns carries the widths (checked in the engine image's WeasyPrint: 20/44/38/40/40 mm with it, five equal 36.4 mm without). Six fingerprints recomputed; each differs from the earlier one only by the stylesheet.
- 9: `_load` applies the field-level read permissions before returning a record.
- 43: one more bench user (accounts user of company 1 limited to another customer) in tests 02 and 04.
- 16: refused when a permission query hook exists for ledger entries or `*`, a permission query Server Script exists for ledger entries, or the user has no read right. No other Server Script type can hide list rows (DocType Event and API scripts add no list condition); none found that his check misses.
- 19 part 2: an end date before the start date is refused before any read; the records' own names are used.
- 20: `statement_too_long` right after the report.
- 4 (55, 57): the seven duties of the caller are a block at the top of `document_reader.py` (the PDF cap of 1,000 entries under duty 4); `customer_statement.py` says the last figure is the sum of the ledger entries compared with the engine's closing row.
- Open, his own answers to follow, not built: 5, 19 part 1, 21. Next slice (his list): 13, 43 read without print, 19 Account limit, 23, brand font and the DejaVu Sans licence line.

## Tokens or cost
Unknown.

## Next step
ERP-025 slice 7 (see the coordinator's result file): engine method and gateway route, the invoice-side permission gap, addresses on the cards, native Arabic review.
