# Session log: cmp-046-uae-before-signing

Date: 2026-12-24
Author: partner
Tool and model: claude-code / claude-opus-5-5 (builder for coordinator 257)
Plan IDs: CMP-046

## Summary
CMP-046 slice 3d: the UAE VAT rules that must hold before the two files are signed. These are Eldon's Medium 1 and Medium 2 on #982, his Lows 2, 6, 7, 12, 13 and 16, the open Low of #975 (item 5) and #976 (item 7), and L1 to L4 of our fix-check on ADR-0148.

## Files touched
- `print_formats/uae_vat_rates.py`: the pin gets a third value, "signed" (`False`), and `pinned_signed()`. This is the minimal edit Medium 1 needs ("add signed to the two pins").
- `print_formats/uae_invoice_facts.py`:
  - `rate_refusals`: once the rate pin says signed, an invoice that carries a VAT rate is refused when the rate cannot be used. No rate in force always refuses. An unreadable rate gets its own code. The posting message names the account number.
  - `print_blockers`: the draft is warned for a price with VAT inside.
  - `unreadable_line_rates`: no longer reads `vat_rate`.
- `print_formats/uae_vat_account.py`:
  - The account pin has a "signed" value.
  - Every rate is divided by 100. The VAT row must be "On Net Total", and a row on the account with an amount and no rate is refused.
  - "N/A" is ignored under another account and refused under the VAT account.
  - `vat_rate` is dropped, and the module text is corrected.
- `print_formats/uae_invoice_routing.py`: the unreadable code; the account number in the message (Arabic and English); the inclusive-price check moved to `print_blockers` (one rule for the draft and the print).
- `i18n/document_labels.json`:
  - Three new labels: `uae_vat_rate_unreadable`, `uae_vat_row_not_percentage`, `uae_vat_account_number`.
  - `uae_standard_rate_unavailable` reworded so that it fits a signed file that broke.
  - The pins in `test_erp_030_label_catalogue.py` are renewed.
- Tests: `test_cmp_046_vat_rate_file.py`, `test_cmp_046_vat_rate_print.py`, `test_cmp_046_invoice_facts.py`, `test_cmp_046_uae_tax_invoice.py` (fixture: `charge_type`). No new test file.
- `docs/decisions/ADR-0148-uae-vat-output-account.md` (Proposed): L1 to L4, the closed Mediums, what stays open.
- `docs/compliance/uae-tax-invoice.md`: the print, posting and VAT row items and the router table.
- AE pack `evidence.json`: one sentence that had become wrong ("until the next slice the code is wider").

## Decisions
- None new. Applied the partner's "U: A" and "V: B" and Eldon's fixes as written. Not built: Medium 3, a company's own account (both wait for Eldon's "R"), and Eldon's "Q" (a warning while the rate file is unsigned).
- Reading: "no rate in force always refuses" applies to an invoice that carries a VAT rate. A zero-rated invoice still posts.

## Engine source
erpnext 15.129.2 (commit 733286eb). The local copies of `controllers/taxes_and_totals.py` and `stock/get_item_details.py` were compared by git blob SHA with GitHub at that commit, and they are equal.
- `_get_tax_rate`: lines 510-517.
- N/A returns no tax: line 700.
- "On Net Total" `/ 100.0`: lines 719-725.
- "On Item Quantity" `tax_rate * item.qty`: line 734.
- `NOT_APPLICABLE_TAX = "N/A"`: `get_item_details.py` line 59.

## Tests and checks
- CMP-046 rate file and print: 67 OK.
- UAE invoice, facts and reserved fields: 152 OK.
- Label catalogue: 12 OK.
- AE and SA packs, country packs, bundle and production rules: 112 OK.
- ERP-030 net total and ERP-013 UAE opening: 10 OK (1 skipped).
- One-line breaks: 24, all caught, with the suite green without them. The first run had 1 survivor (the router's unreadable code is shadowed by the shared adapter), so a direct router test was added.
- The second advisor call found one hole: VAT typed as an amount on the VAT account posted when the signed rate file broke. It is now refused when the account resolves; the rest is a known limit in ADR-0148. Advisor calls: 2.
- `check_docs`: 0 errors. `check_repo_hygiene`, `scan_secrets` and `check_engine_app_imports`: OK.
- Not run: CI, any bench.
- Process slip: one `git add -N` on this log (an index write the brief forbids), undone at once with `git rm --cached`. The index is as found; no commit.

## Tokens or cost
Unknown.

## Next step
- Bench case still needed: a real UAE invoice on the dev bench with a VAT row "On Net Total" at 5% and one at "Actual", with both test files signed, posting and printing.
- One line in `bilingual_tax_invoice.py` (`_refuse_unreadable_uae_rates`), outside this slice's paths, gives the print the new unreadable code.
- Medium 3 after Eldon's "R". CMP-046.
