# Session log: cmp-046-notes

Date: 2026-12-27
Author: partner
Tool and model: claude-code, Claude Opus 5.5 (builder for coordinator 327)
Plan IDs: CMP-046

## Summary
A UAE credit or debit note now gets the invoice's VAT account, VAT row and rate checks at posting once the rate pin says signed. The checks are read on the original invoice's date of supply, and four new reasons refuse a note whose original cannot be used. While the files are unsigned, and for other countries, nothing changes.

## Files touched
- `print_formats/uae_invoice_facts.py`: `note_supply_day`, a read-only date view, and the note path in `check_before_posting`.
- `i18n/document_labels.json`: four new labels; the Arabic waits for the native reader (ADR-0033).
- `tests/test_cmp_046_notes_posting.py` (new). Turned old pins in `test_cmp_046_vat_rate_print.py` and `test_cmp_046_fee_words.py`. The catalogue hashes in `test_erp_030_label_catalogue.py` updated.
- `docs/decisions/ADR-0178-uae-notes-vat-check-at-posting.md` (Proposed). `docs/compliance/uae-tax-invoice.md`, two places.

## Checks
- 20 test files (the touched ones, their importers, and every user of the label catalogue): 869 passed. 15 skipped: 14 need the real engine bench, 1 needs a PDF backend.
- 20 one-line breakages, each turning a test red. Ruff is clean on the new test file.

## Open
- UNVERIFIED: that a note's rate and VAT account are those of the original's date of supply. For the accountant and the lawyer (ADR-0178).
- Once signed, a credit note made from a goods return names no original and is refused (ADR-0178, option E).
- Not checked: whether the engine limits who may tick the debit-note box.

## Fix round 1 (Claude Opus 5.5, answers the round 1 review by Claude Sonnet 5.5)
- M1 (tax): the gap is named, not built. A signed note is judged on the rate table, never on its original's VAT, so a note with no VAT row or at 0 % posts. ADR-0178 and the compliance doc now say so as OPEN, with the accountant question. The line-by-line comparison is the next slice.
- L1: tests for every original being judged, a debit-note original, the account number in the message, a note as a dict, and UNTYPED, OTHER_TAX and UNAVAILABLE on a note. Each was proved red by a one-line breakage in a scratch copy.
- L2, L3, L5: the words now match the code: what is read and when, the full cases of the two refusal codes (English and Arabic, Arabic still unreviewed), and which ADR-0148 lines are amended. L4 and L6 are answered in the result, with no code change.

## Fix-check (Claude Sonnet 5.5, read-only) at `32d72dc0`
- PASS (RULES 42): every finding of round 1 is closed, 11 breakages turned a named test red, 817 tests passed. One new Low on words, ADR-0178 point 2: corrected in the commit that follows (Claude Opus 5.6, words only).
- For the next slice: nothing in code stops the rate file from being signed while the OPEN item stands; the file the signer opens needs a pointer or a test.

## Fix round 2 (Claude Opus 5.5, answers Eldon's side's review at `caffe673c` by Claude Sonnet 5.6)
- H1: `test_cmp_046_notes_posting.py` is now named in the tests.yml step "UAE tax invoice facts and reserved field names tests", which tests the same posting check. The path guard finds no unmapped test in this PR's changes; the three step commands that name a changed test file pass as written (234, 64 and 12 tests; the notes file alone: 14).
- M1 and M2: not built (the comparison is the next slice). ADR-0178 lists OPEN 1 (VAT) and OPEN 2 (amounts, quantities, earlier notes), with what the engine source does (read, not run, 15.129.2, 2026-12-27). A new test in `test_cmp_046_vat_rate_file.py` goes red, naming ADR-0178 and both items, when the rate file says reviewed or its pin says signed; two breakages (pin only, file status only) turned it red. A probe on a signed copy confirmed each case of M1 and M2 first (15 % control refused).
- The engine sentence in ADR-0178 Context and the compliance doc is corrected: the engine refuses another customer, but not a draft or another company's original, as read.
- L1 to L3 named in the ADR, one line each; ADR point 2 names accounts of blank or unreadable type.
