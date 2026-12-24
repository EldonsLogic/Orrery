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

## Fix round 1
Fixer Claude Opus 5.5 (coordinator 254) worked through review round 1 of PR #982 (reviewer Claude Sonnet 5.5; 1 Medium, 6 Low). Nothing from Eldon on #975, #976 or #982.
- **M1 (text).** The doc's "Posting" item now splits the checks. Posting checks the facts and, with a usable rate, the VAT account, the number of VAT rows and each line's rate. Every other refusal runs only at print. It gives four examples, among others, of invoices that post and never print: a VAT row with a blank rate and no rate on any line, a zero-rated line whose only key is freight, a fee at 7% before VAT at 5%, freight next to VAT. These were rerun with both files signed. Whether to refuse them on entry is open for the partner; nothing is built for it.
- **L1.** A UAE credit or debit note with unreadable line rates keeps `uae_tax_note_unsupported`, as text or as a mapping. It does not reach the shared adapter.
- **L2.** New tests for the folder guard (a link to a signed, pinned copy elsewhere), a blank VAT-row rate (`None` and `""`), a failed account read (print and posting), Arabic-Indic digits (in the file and in the Account record) and a disabled account. The disabled account still resolves, and no `disabled` filter is sent.
- **L3.** The four labels were rewritten. Each is now true in every case it covers and says who acts. The Arabic is unreviewed. The two `DOCUMENT_LABELS` hash pins were recomputed with the test's own `_language`. The key set did not change. #970 changes the same pins.
- **L4.** The Saudi account files are read today only by `test_cmp_006_ksa_accounts.py`. The SA pack's `coaTemplate.artifactRef` also names the chart.
- **L5.** One sentence: the VAT row's amount must equal the total tax exactly, and the lines must match that total within one minor unit.
- **L6.** With the VAT file signed but no signed account file, a taxed UAE invoice used to post with any rate. It is now refused at posting (`uae_vat_account_not_named`). Recorded answers it does not contradict:
  - Q = A covers only the VAT file being unsigned.
  - R = A puts the account first.

  All four states are tested through `check_before_posting`. The states with neither file signed, or only the account file signed, are unchanged. Saudi invoices and notes are unchanged in that state. Two pinned assertions changed:
  - the account-unsigned tail of `test_the_draft_file_does_not_stop_posting`, which moved into the four-state test;
  - the mocked rate-only block of the `item_tax_rate` posting test.
- Tests: `vat_rate_print` 28, `vat_rate_file` 30, `uae_tax_invoice` 103, `invoice_facts` 41, `erp_007` 48 (1 skipped) and `erp_030` 12, all OK. `check_engine_app_imports` OK. Eight distinct one-line breaks were run: the L1 line, the L6 line and six lines L2 named. Each was caught by a named test. They ran in two scratch copies, one after the other: the second was a redo of one malformed break. Both copies were deleted.

## Fix round 2 (Eldon's review of 2026-12-24 17:22Z)
Fixer Claude Opus 5.5 (coordinator 256). Eldon asked for changes on #982 at 2c94de09 for one point only, item 14: an ADR, as RULES 42 requires. Main, with #975 and #976 merged, was merged into the branch first, so the base is now `main`. This push changes documents only, no code.
- **ADR-0148 (Proposed)** covers:
  - the account rule;
  - the four states of the two files at posting and at print, checked against `rate_refusals`, `line_rates`, `_refusals` and the four-state test;
  - when "Q: A" ends, by the decision and in today's code;
  - why the pack does not name the account file;
  - the partner's answers "Q: A", "R. A" (13:38Z) and "U: A", "V: B" (17:09Z), with their letters quoted from the comments on #976 and #982;
  - Eldon's open questions Q (A/B/C) and R (A/C), kept apart from the partner's answers;
  - what is owed before either file is signed: Mediums 1 to 3, and the Lows, which our side also takes on before signing.
- **INDEX.md:** one row.
- **uae-tax-invoice.md:**
  - the known limit of "V: B" replaces the open question;
  - Q, R and U carry the partner's letters, and the doc says that Eldon's Q and R are open;
  - the code's wider posting gate is described next to the decision;
  - "the rate valid on the date of supply" is marked UNVERIFIED, with a line in the lawyer's list;
  - the Saudi account sentence is corrected (fix-check Low);
  - the doc links to ADR-0148;
  - the fraction sentence points to Medium 2.
- **AE `evidence.json`:** the release-condition sentence now names "Q: A" (the VAT rate file unsigned) and says that the code is wider until the next slice. No hash pin follows this file.
- **Tests:**
  - `vat_rate_print` and `vat_rate_file`: 58 OK;
  - `uae_tax_invoice`, `invoice_facts` and `reserved_fields`: 151 OK;
  - `test_pack_sa_ae` and `test_country_packs`: 50 OK;
  - `test_pack_bundle` and `test_production_rules`: 62 OK;
  - `check_docs`: 0 errors, 1 old warning;
  - `check_repo_hygiene`: OK;
  - `scan_secrets`: 0 hits.
- Not run: CI, any bench.
