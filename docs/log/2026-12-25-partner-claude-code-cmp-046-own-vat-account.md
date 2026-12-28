# Session log: cmp-046-own-vat-account

Date: 2026-12-25
Author: partner
Tool and model: claude-code / Claude Opus 5.5 (implementation sub-agent of coordinator 287; advisor called twice)
Plan IDs: CMP-046

## Summary
On top of #1059 (head b2122741). Goal as briefed: "once the files are signed, a UAE company may book VAT on an account number of its own that an accountant confirmed, from a start date on, while our number stays the default; and every open Low below is closed or answered." This slice builds the start date of our number; a company's own account is a design (the coordinator's result file), not code.

- Decided (quoted, nothing more claimed): the partner, in chat, 2026-12-25 09:41Z, "1: A" to the card "may a UAE customer book VAT on an account number of its own, instead of ours?", option A as shown: "yes, once an accountant has confirmed it, with a start date; our number stays the default" (posted on #1027). On #1059 the partner confirmed the warning for VAT typed only as an amount: "8 to 10 ok".
- Medium 3 on #982: the account file names each number with a start date (`vat_output_accounts`, version 0.2.0, pin changed, still unsigned, number and start UNVERIFIED). An invoice is judged by the number in force on its date of supply; before the first start: `uae_vat_account_not_in_force`.
- Eldon's side: "On Item Quantity" judged as typed; a computed row at rate 0 with an amount and no rate anywhere judged as typed (line 1 of the read at b2122741; closes the failed-read exception); lines 3 to 6; second-read Lows (which type to set, "N/A" words; the typed levy already has words of its own); the return added to ADR-0148's open list.
- Comparison of b2122741 with this tree: 42 invoice kinds x 8 file states, 336 cases. With today's unsigned files posting and print are identical; draft words differ on 5 kinds (line 4). Every other difference refuses more, never less.

## Files touched
- `print_formats/uae_vat_account.py`, `uae_invoice_facts.py`, `uae_invoice_routing.py`; `apps/engine/compliance/uae/vat_output_account.json`; `i18n/document_labels.json` (2 new labels, 2 changed, Arabic unreviewed).
- Tests: `test_cmp_046_draft_warning.py` (+10 tests), `_vat_rate_file.py`, `_vat_rate_print.py`, `_fee_words.py` (turned expectations), `test_erp_030_label_catalogue.py` (hashes).
- `docs/decisions/ADR-0148-uae-vat-output-account.md` (stays Proposed), `docs/compliance/uae-tax-invoice.md`, AE `evidence.json` (one sentence).

## Tests
- CMP-046 files 273 OK; ERP-030 files 22 OK (1 skipped); the four country pack files that read the AE pack 108 OK; check_docs, scan_secrets, hygiene, engine imports pass. The whole country pack folder: 21 fail on a missing `cryptography` module in this venv, not compared with the base. 12 changes each turn a test red when taken out. No bench.

## Decisions
- None new. Not built: a company's own account (design in the result file) and the second percentage row (goes to the partner as a card).

## Next step
- The coordinator commits and pushes the branch; a review by a different model. Waits: the partner on the second percentage row; the accountant on 2210 and its start date.
## Fix round 1 (coordinator 290, Claude Opus 5.5, advisor called twice)
- Review F1 to F8 at 3962dd82: changeover checklist and a start behind posted invoices named in ADR-0148 and uae-tax-invoice.md; the fee before the first start named (kept: fail closed; it narrows "V: B", a point for the partner); the typed-VAT draft words now say "usually" and "not worked out from a rate" (Arabic unreviewed); `typed_code`'s unreachable branch deleted; the pin tests take only `True`; the joined comments split; three computed kinds named. Correction to the "Decided" line above: "with a start date" is the card's wording; the sentence posted on #1027 has no start date. With today's unsigned files posting and print do not change; only draft words differ. CMP-046 274 OK, erp_030 22 OK, AE pack 108 OK.
