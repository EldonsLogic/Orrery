# Session log: erp-019-hijri-digit-order

Date: 2026-12-19
Author: partner
Tool and model: claude-code / Claude Opus 5.5 (builder sub-agent, no commits)
Plan IDs: ERP-019

## Summary
The numeric Hijri date on the tax invoice now reads year, month, day with Arabic-Indic digits, through the same left-to-right marks the quote and purchase order already use. Before, it showed the day first and the year last.

## Files touched
- `apps/engine/change_engine/change_engine/print_formats/bilingual_tax_invoice.py`: new `_ltr_hijri`, holding the digit and direction handling moved unchanged out of `branded_documents._hijri_rows`; the tax invoice's Hijri row calls it.
- `apps/engine/change_engine/change_engine/print_formats/branded_documents.py`: `_hijri_rows` calls `_ltr_hijri`. The helper sits in the invoice module because this module already imports from it; the other way round would be a circular import.
- `apps/engine/change_engine/change_engine/tests/test_erp_016_branded_templates.py`: two new tax invoice tests, one new delivery note assertion.
- `apps/engine/change_engine/change_engine/tests/test_cmp_005_hijri_dates.py`: one assertion updated.
- This log.

## Two assertions changed on purpose
- `test_the_tax_invoice_hijri_cell_is_unchanged` pinned the old value without marks. `test_the_tax_invoice_prints_the_hijri_date_year_month_day` replaces it.
- `test_dual_date_print_derives_from_issue_date_and_ignores_cached_hijri` (CMP-005 file, but it tests this invoice renderer) expected the old value.

## Behaviour
- Changes only the numeric line of the Hijri row, only with `numberSystem: eastern_arabic`, and only when the row prints. Western digits are unchanged.
- The month-name lines (Arabic and English) already read correctly and are untouched.
- The legal Gregorian date, amounts, tax figures, QR and the rule for when the row prints are unchanged. The plain Saudi print called without settings still shows the row, as before; the installed print still keeps it off.

## Tests and checks
- Python 3 virtualenv with `hijridate==2.6.0` and pytest, `PYTHONPATH=apps/engine/change_engine:.`: `test_erp_016_branded_templates` 211 passed; `test_erp_037_review_lows` 28; `test_erp_007_bilingual_tax_invoice` 39, 1 skipped; `test_cmp_005_hijri_dates` 28, 1 skipped; `test_cmp_005_calendar` 3; `test_cmp_046_uae_tax_invoice` 66; `test_erp_017_branded_emails` 38.
- Red on main: with origin/main's two renderer files the new order test fails in all four Arabic-digit cases (plain and branded, Saudi and neutral), and so does the updated CMP-005 assertion. `test_the_hijri_row_is_the_only_change_to_the_tax_invoice` passes on main too: it is a guard, not a proof of the fix.
- First red run was invalid: the new tests missed an import and failed everywhere. Fixed, and every run of that file repeated.
- Mutations (scratch copies): invoice bypasses the helper, the same five failures; marks added to Western digits too, caught; `_hijri_rows` with its old inline code, nothing fails (the move is neutral).
- Byte comparison, 36 renders before and after (both invoice renderers and modes, quote, purchase order, delivery note; row default, on, off; both digit systems): 31 identical. The other 5 are the Arabic-digit invoices that print the row, and each equals the old file with only the Hijri value replaced.
- Headless Chrome, horizontal position of each date part: the four invoice renders went from day, month, year to year, month, day. The Western-digit invoice, quote and delivery note did not move.
- `check_docs.py` 0 errors, 1 warning (older log, not touched); `scan_secrets.py` 0 hits; `check_repo_hygiene.py` OK.

## Other documents looked at
- Quote, purchase order, delivery note: correct already, through `_hijri_rows`. The delivery note had no Arabic-digit test; it has one now.
- UAE tax invoice and branded emails: no Hijri row.
- Not documents: the web date picker formats Hijri with Western digits, and the desk companion fields store Western ISO text.

## Not checked
- PDF output, the real-bench suite, and `check_lanes.py` (it needs a commit range; CI runs it).
- A native Arabic reader has not confirmed the order.

## Decisions
- None needing an ADR.

## Open items
- ERP-019 stays `doing`: company settings do not reach the renderers (CMP-052), announced moon-sighting overrides are not consulted (after CMP-024), and the Arabic labels await a native reader (ADR-0033).
- The tax invoice has no 1365 AH floor (Q-145), unlike the quote, purchase order and delivery note, so it prints a Hijri date for 1343 to 1364 AH. Not changed here: it would change when the row prints.

## Advisor
- Two calls (tax task): before editing, and before declaring done.

## Tokens or cost
Unknown.

## Next step
Coordinator: commit, open the PR (Tier 3, tax document), get the different-model review, the RULES 42 review and Eldon's line-by-line record.

## 2026-12-19: fix round 1 on PR #858 (Claude Opus 5.5, builder sub-agent, no commits)
Findings from the round 1 review (Claude Sonnet 5.5). This replaces the open item above about the missing 1365 AH floor.

- **Medium, fixed.** The tax invoice printed a Hijri date for 1343 to 1364 AH. It now omits the row before 1365 AH (Q-145), like the quote, purchase order and delivery note. The check and its one constant moved out of `branded_documents.py` into `_printable_hijri` in `bilingual_tax_invoice.py`; both callers use it and each keeps its own warning log. The Gregorian date still prints.
- **Low, no code change (as briefed).** A numeric Hijri date copied from the page with Arabic digits carries invisible direction marks, and Hijri date entry refuses it. It fails closed, and the quote and purchase order already behave this way. Stated as a known limit in the PR.

Tests: two new in `test_erp_016_branded_templates.py`, over both renderers, both modes and both digit systems. Before the floor (1945-12-04, 1930-05-05): the print equals the one with the row off, the Gregorian date is there, and one `calendar_range` warning without the date is logged. At and just above the floor (1945-12-05, 1945-12-06): the row prints.
- `test_erp_016_branded_templates` 213 passed; `test_erp_037_review_lows` 28; `test_erp_007_bilingual_tax_invoice` 39, 1 skipped; `test_cmp_005_hijri_dates` 28, 1 skipped; `test_cmp_005_calendar` 3; `test_cmp_046_uae_tax_invoice` 66; `test_erp_017_branded_emails` 38; `test_erp_013_review_fixes` 81.
- Red on the reviewed head (668385606): all 16 before-the-floor cases fail, nothing else. The at-the-floor test passes there too: it guards the boundary. Moving the floor to 1366 in a scratch copy fails it.
- 432 renders compared with that head (plain and branded invoice as standard, simplified and neutral; quote, purchase order, delivery note; 8 dates from 1924 to 2077; row default, on, off; both digit systems): 400 identical. The other 32 are tax invoices dated before the floor that printed the row, and each now equals its row-off print.
- Outside dev and test the branded invoice with the row on is still refused at every date tried, because of unreviewed Arabic labels. Before the floor the label it names is now `powered_by` instead of `hijri_month_names`.

Not checked: PDF output, the real-bench suite, `check_lanes.py` (needs a commit range; CI runs it).
Advisor: two calls (before the approach, before done).
