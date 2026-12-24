# Session log: erp-025-document-reader

Date: 2026-12-24
Author: partner
Tool and model: claude-code (Claude Opus 5.5), builder for coordinators 232 and 233
Plan IDs: ERP-025

## Summary
ERP-025 slice 6: one shared reader reads a payment receipt or a customer statement from engine records as the asking user and renders it as HTML or as an A4 PDF; later statement pages carry the customer's name and a page number. Stacked on #919.

## Files touched
- `apps/engine/change_engine/change_engine/print_formats/document_reader.py`: new. `render_document_for_user(kind, request)` and `render_document_pdf(html)`; the closing figure's check is `_ledger_balance`, guarded by `_no_rows_hidden`.
- `print_formats/customer_statement.py`: the customer's name as a first `<thead>` row (print engines repeat it on every page).
- `print_formats/document_layout.py`: statement only: balance rows never start a page, a named page with a digits-only page number (`counter(page) / counter(pages)`, left to right), style of the name row.
- `tests/test_erp_025_document_reader.py`: new offline suite (stand-in engine module).
- `tests/test_erp_025_document_reader_real_bench.py`: new bench suite (restricted users, real report, PDF).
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
- Not checked: GitHub CI; a permission-query hook on ledger entries (none is registered today in the engine or our app) would hide entries from both the sum and the report and is not covered by the limits check; a native Arabic read; the page number and the name row in any print engine but WeasyPrint.

## Tokens or cost
Unknown.

## Next step
ERP-025 slice 7 (see the coordinator's result file): engine method and gateway route, the invoice-side permission gap, addresses on the cards, native Arabic review.
