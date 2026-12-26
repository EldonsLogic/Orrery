# Session log: cmp-046-uae-fee-words

Date: 2026-12-25
Author: partner
Tool and model: claude-code / Claude Opus 5.5
Plan IDs: CMP-046

## Summary
Goal (from the coordinator's brief): "a UAE invoice with a fee, freight or rounding typed beside a right VAT row gets a refusal that names the wrong row and says what to do, and every rule of the check has a test." Done for the small points of Eldon's side's read of #1027 that must close before the UAE VAT rate file is signed. Stacked on #1027 (cut from its head 11e42831). Builder: Claude Opus 5.5, no git writes; the coordinator commits.

## Files touched
- `apps/engine/change_engine/change_engine/print_formats/uae_vat_account.py`: new code `uae_tax_row_typed_beside_vat`; `right_vat_row` (one row on the named account, "On Net Total", 0 % included); `typed_row_names` (the row's description as plain text, tags stripped, the row's own leading account number dropped as the engine may fill "2300 - City Fee", HTML-escaped, at most 60 characters; a blank one by its position); `typed_on_tax_account` now asks the same row list, so the same invoices are refused.
- `.../print_formats/uae_invoice_facts.py`: `rate_refusals` gives the new code beside a right VAT row, the old `uae_vat_row_not_percentage` otherwise; `check_before_posting` adds "Row as entered:" and the names. No account number.
- `.../i18n/document_labels.json`: two new labels (unreviewed Arabic, ADR-0033); one sentence added to `uae_vat_row_missing` and `uae_vat_account_not_in_books` ("If no VAT is due, enter the fee as an invoice line.").
- Tests: new `test_cmp_046_fee_words.py` (named in `.github/workflows/tests.yml`); two assertions in `test_cmp_046_vat_rate_print.py` now expect the new code beside a right VAT row; label pins recomputed in `test_erp_030_label_catalogue.py`.
- `components/compliance/country_pack/packs/ae/0.1.0/evidence.json`: one sentence (Eldon's side recommends "C", the partner's answer pending).
- `docs/compliance/uae-tax-invoice.md`: "three things ... and nothing more" corrected (the typed-amount check is a fourth), the new code and the sentence recorded.
- `docs/decisions/ADR-0148-uae-vat-output-account.md` (Proposed, edited in place with a dated note): the engine's UAE chart does have "Shipping & Handling" and "Sales Tax Payable", both without a type (`ae_uae_chart_template_standard.json` lines 376, 381, 15.129.2, checked in an extracted copy whose `__version__` is 15.129.2); new code and sentence recorded.

## Decisions
- None new. The message for a typed row beside VAT says "If it is a fee or a rounding difference, enter it as an invoice line" (conditional, because an excise row cannot become an invoice line, ADR-0148). Delivery is not mentioned (waits for the partner's yes).
- Point E (pack checks the router skips): already listed at `uae-tax-invoice.md:128` since 0fe8365b1 and matches `certification.py:258-259`; no edit.

## Evidence
- 18 one-change breaks in a scratch copy: 18 red.
- Same 18 invoices in 4 file states on 11e42831 and here: posting outcome identical in all 72 cells; only the code changes, in 4 cells, all beside a right VAT row.
- Tests (venv with pydantic 2): CMP-046 four files 186 OK; facts, reserved, labels, discount 72 OK; nine engine print and email files 529 OK; country pack tests: all pass except 21 in `test_ed25519_verifier` and `test_signer_file_and_key_loss`, which need the `cryptography` module this venv lacks (not touched here). check_docs 0 errors, secrets, hygiene, engine imports OK.
- Advisor calls: 2.

## Tokens or cost
Unknown.

## Next step
- Bench: a real signed-files UAE invoice with a fee typed on a tax account beside 5 %, to see the message in the engine's dialog. CMP-046.
- Waits for the partner: a blank account type (card OO), the delivery sentence, "Q", "R", debit notes, excise.

## Fix round 1 (review of #1049 at 0975de1e: M1, L1 to L4)
- M1: the "enter it as an invoice line" sentences in `uae_vat_account_not_in_books`, `uae_vat_row_missing` and `uae_tax_row_typed_beside_vat` add, in both languages, "That line then has its own VAT treatment: ask the company's accountant about it." Listed as open for the accountant in a new "Open for the accountant" part of `uae-tax-invoice.md`, in ADR-0148's open list and in the ae `evidence.json` signing condition. ADR-0148 says at the delivery point (two places) that freight is a fee, so the same words touch it. No tax treatment decided.
- L1: `uae-tax-invoice.md` names the two codes, drops the "fee as a percentage" condition, and names the four codes that carry the account number.
- L2: `typed_row_names` drops C0/C1 controls (white space kept as a space), U+200B, U+202A to U+202E and U+2066 to U+2069 before the account number is matched; Arabic letters, marks and the joiners stay.
- L3: the raw description is cut to 300 characters before the tag search; a tag the cut leaves open is dropped.
- L4: `uae_tax_row_typed_beside_vat` adds "If it is neither, ask whoever keeps the chart of accounts to check the row." (both languages).
- Label pins in `test_erp_030_label_catalogue.py` recomputed. New Arabic is unreviewed (ADR-0033).
- Evidence: the 3 new tests and the changed one ran red before the fix (15 failures), green after. 0975de1e against here, 57 invoices (odd descriptions included: None, a number, controls only, 40,000 "<", a long open tag) in 4 file states: 228 cells, codes and posting outcome identical, no exception. CMP-046 four files 189 OK; label catalogue, facts, reserved fields 62 OK; country pack sa/ae, certification evidence, country packs 58 OK. check_docs, secrets, hygiene, engine imports exit 0. Advisor calls: 2.
