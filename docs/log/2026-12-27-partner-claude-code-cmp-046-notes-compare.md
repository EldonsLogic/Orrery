# Session log: cmp-046-notes-compare

Date: 2026-12-27
Author: partner
Tool and model: claude-code / claude-opus-5-5 (author); coordinator Claude Opus 5.6; reader Claude Sonnet 5.5
Plan IDs: CMP-046

## Summary
Part A: ADR-0178 accepted (both founders, 2026-12-27) and the four open Lows of the fix-check of #1111 closed. Part B: a UAE credit or debit note compared line by line with its original invoice (OPEN 1 and 2 of ADR-0178), built strict and held back in ADR-0179 (Proposed).

## Files touched
- Part A: `docs/decisions/ADR-0178-uae-notes-vat-check-at-posting.md` (Accepted, with the founders' words; engine list adds Update Stock; rate limit not for a rate-0 original line; OPEN 1 names a line rate of 0, OPEN 2 currency and exchange rate), `docs/decisions/INDEX.md` (status), `docs/compliance/uae-tax-invoice.md` (same Lows, status), `docs/PLAN.md` (CMP-046 row: pointer to ADR-0178 and its two OPEN items), `apps/engine/change_engine/change_engine/tests/test_cmp_046_vat_rate_file.py` (the hold test also reads `pinned_signed()`).
- Part B (in the next pull request, #1126, not in this one): `print_formats/uae_note_compare.py` (new), `print_formats/uae_invoice_facts.py` (calls it for a signed UAE note), `i18n/document_labels.json` (seven refusal texts, Arabic unreviewed), `tests/test_cmp_046_notes_compare.py` (new), `tests/test_cmp_046_notes_posting.py` (fake engine with stored lines and tax rows; three turned cases: another currency, two invoices with the same date), the hold test's message, `.github/workflows/tests.yml` (new test file in the CMP-046 facts step), `docs/decisions/ADR-0179-uae-note-lines-against-the-original.md` (new), `docs/decisions/INDEX.md`, `docs/compliance/uae-tax-invoice.md`.

## Decisions
- ADR-0178 Accepted: the partner, to card 3 (#1111 with ADR-0178, "Same VAT checks as invoices"; option A "yes"), "3. A", posted in https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8128175389; Eldon, "Yes, approve #1111" (review 6522857230 on #1111: a decision on the card, not a line-by-line read). The accountant and the lawyer have not answered.
- ADR-0179 Proposed: strict readings for the accountant (one note, one invoice; same rate, currency and rate of exchange; credit notes held to what is left; a debit note only raises; locks).
- Correction to the log of #1111 (review finding 6 of the fix-check of #1111): its line "A probe on a signed copy confirmed each case of M1 and M2 first" is too broad. The builder's probe confirmed: no VAT row, a 0 % row, 5 % on a 0 % original, a note 1000 times the original, a return with linked lines and no `return_against`; 15 % refused. A line rate of 0, a USD note and several notes were probed later by the reader, not by the builder.

## Market tag
The CMP-046 row of the plan got a pointer to ADR-0178; its market tag stays AE.

Market tag change: CMP-046 (ADR-0165)

## Tokens or cost
Unknown.

## Next step
CMP-046: the accountant's answers to ADR-0179's questions; then the PR that accepts ADR-0179 removes the hold test. Outside this task's paths: the label catalogue hashes in `test_erp_030_label_catalogue.py` change with the seven new texts.
