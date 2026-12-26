# Session log: cmp-046-rules-stamp

Date: 2026-12-26
Author: partner
Tool and model: claude-code / Claude Opus 5.5 (implementation sub-agent of the coordinator; advisor called twice)
Plan IDs: CMP-046

## Summary
CMP-046 slice 3e, on branch `cmp-046-rules-stamp` (base 5b6b7d8d8, the head of #1059): a posted UAE Sales Invoice now carries a server-written rules stamp, which records which rule files its rate check read and whether it really checked (ADR-0177, Proposed).

- Decision quoted: the partner, in chat, 2026-12-26 about 10:52Z, "go on, proceed with the recommendations". That is A on the card "rules stamp": the UAE Sales Invoice now in CMP-046, honest about the draft state; the other documents and the real registry pin later, in one new row. Eldon has not answered this card.
- New `print_formats/rules_stamp.py` builds canonical JSON from what the check of the same posting call read. The rate-file reader, the account-file reader and the pack loader report the identity of their bytes. `rules_stamp.py` reads no file of its own.
- New hidden field `custom_uae_rules_stamp`, read-only, not copied, locked after posting. It reaches existing sites through a second patch line (` #rules-stamp`). A draft save, a note and a company outside the UAE empty it. A cancel puts back the stored one (`before_cancel` hook, because the engine saves a cancel without checking locked fields). The only new refusal: a stamp that cannot be written.
- Words, F4 of the c300 review: the second-tax-row message and its draft sentence no longer send the user to "set the type". With a type other than Tax the invoice posts but usually cannot print. "Never" would be false: a row that cancels the amount lets it print (ran). F5 was already right at the base: the label names an account "whose type is blank or cannot be read".

## Files touched
- `print_formats/rules_stamp.py` (new), `uae_invoice_facts.py`, `uae_invoice_routing.py`, `uae_vat_rates.py`, `uae_vat_account.py`
- `hooks.py` (one line: `before_cancel`), `patches.txt` (one line), `patches/cmp_046_uae_invoice_facts.py` (docstring)
- `i18n/document_labels.json`: two new labels and the F4 words
- Tests: `test_cmp_046_invoice_facts.py`, `test_cmp_046_vat_rate_print.py`, `test_cmp_046_reserved_fields.py`, `test_cmp_046_draft_warning.py`, `test_erp_030_label_catalogue.py` (hashes)
- `docs/compliance/uae-tax-invoice.md`, `docs/decisions/ADR-0177-uae-invoice-rules-stamp.md`, one row in `docs/decisions/INDEX.md`

## Tests
- CMP-046 files and the erp_030 label catalogue: all pass, no bench (counts in the result of the coordinator's brief).
- 26 one-change breaks were run. 25 turned at least one test red. One survived because it was an equivalent rewrite (the rate file's SHA set one line later); it was replaced by a real break, which turned red.
- Old against new code, 31 invoice kinds in 10 states of the files: posting and print give the same answers in 310 cells. The only differences are the F4 words, in 4 cells.

## Decisions
- ADR-0177 (Proposed). It needs Eldon's line-by-line read and the RULES 42 security review.
- Open, not fixed here: a cancel also keeps the caller's values for the six facts (pre-existing). The typed-amount message `uae_tax_row_account_type_blank` still says "set the type of the account", and a type such as Chargeable then lets the invoice post but not print. That is the same trap as F4, outside the words of this task.

## Tokens or cost
Unknown.

## Next step
- Review by a different model. ADR-0177 lists what only a real engine can prove; the exact bench steps are in the coordinator's result file.

## Fix round (review c301, RULES 42 PASS with M1 and L1 to L6)
Fixer: Claude Opus 5.5 (Claude Code), one round; one comment line in `hooks.py` by the coordinator (Claude Opus 5.6). No posting, print or draft answer changed, and no new refusal; a cancel ends the same way but now saves the stored six facts (L6 below).
- M1: a test ties `signed` to the pin for both files. A file that says reviewed under an unsigned pin is stamped `signed: false`, and the rate check is stamped `not_checked_rate_file_unsigned`.
- L1: `changed_during_check` now stamps no version, no SHA-256 and `signed: false`, even when one of its reads was signed.
- L2: an account file whose bytes are not the pinned file gets the new state `not_the_pinned_file`, and its SHA-256 is stamped. It still posts, as before.
- L3: when the stamp cannot be built, the cause goes to the app's log at ERROR before the refusal. A fixed cause is logged in full; any other error is logged by its kind and line only, never its text or a trace. A log that fails does not replace the refusal.
- L4, L5: ADR-0177 now lists "its rate is not verified" under `rate_file_unusable`, and point 6 names the F4 words as the one difference. The compliance doc lists every word.
- L6 (pre-existing): the same `before_cancel` line now also puts back the stored values of the six facts, as stored. This replaces the "open, not fixed here" note above for the six facts. The hidden record of who answered still keeps the caller's value at a cancel (not in the brief).
- Tests: 301 pass across the 7 CMP-046 files (4 new). erp_030 label catalogue, erp_030 net total discount and erp_007 bilingual pass. All 12 one-change breaks of the new code turn a test red.
- Fix-check, round 2 of 2 (Claude Sonnet 5.5, a different model of the same family), `ee084c59b..7fb0342c0`: M1 and L1 to L6 fixed, nothing new at Blocker or High, RULES 42 PASS for `5b6b7d8d8..7fb0342c0`. Old against new code over 182 cells differed only in the new state word. Two wording points about this log are corrected here. Not checked: a real engine.
