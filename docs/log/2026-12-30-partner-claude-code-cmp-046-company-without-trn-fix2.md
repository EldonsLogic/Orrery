# Session log: cmp-046-company-without-trn-fix2

Date: 2026-12-30
Author: partner
Tool and model: claude-code, Claude Opus 5.5, with an advisor (model not shown)
Plan IDs: CMP-046

## Summary
**Card 32 stays open until the plain invoice page exists.** This round does not change that.

Fix round 2 of PR #1182 after the second read (1 High, 4 Low). The supplier's TRN is now the one on the Company record at posting. The invoice's own `company_tax_id` is no longer a source: an invoice whose field holds another TRN than the record (spaces taken away; a blank field against a record with a TRN too) is refused at posting with `uae_supplier_trn_not_current`, and its words say to check the record, edit the draft and save it, and post again. The refusal for VAT without a TRN now names the first VAT mark it found and its row or line. The zero-rated words follow the next slice. No amount, rate or rounding changed.

## Engine facts (pinned source, read 2026-12-30, not run on a real engine)
- `company_tax_id` on Sales Invoice is `fetch_from: company.tax_id`, read only, not `fetch_if_empty`, not allowed on submit (erpnext 15.129.2, `accounts/doctype/sales_invoice/sales_invoice.json`).
- frappe 15.131.0 `model/document.py`: `get_invalid_links` refills such a field when the document is new or not submitted; `_submit` sets docstatus 1 before `save`, so the posting save of a saved draft does not refill it and keeps the value the document holds; an insert refills it (also one inserted already posted). `client.submit` and `desk/form/save.savedocs` build the document from the caller's data.
- So: a draft save, an insert, an amended copy once saved, the engine's opening tool, auto repeat, the point-of-sale merge, the engine's data import and our own opening import (insert, then submit) take the record's TRN. Posting a saved draft later (desk, list bulk submit, API, a queued submission) keeps what the draft holds, or what a caller sends.
- A list bulk submit shows only "Cannot submit <names>." and logs the reason; this is the engine's way for every refusal, and opening one draft and posting it shows the message. A queued submission unlocks the draft when its job starts and records a failure with its error.
- The desk does not save an unchanged draft ("No changes in document", `public/js/frappe/form/save.js`), so the words say to edit the draft and save it.

## Findings and what was done
- High: `invoice_parties` gets `seller_tax_id_from_record` (default off; only the UAE copy turns it on), so the copy, the draft warning, the plain-invoice question and the VAT judgement read the record's TRN. `copy_at_posting` refuses an invoice whose own field differs (`trn_not_current`, also when the country pack cannot be read). The Saudi and neutral prints read as before (test).
- Low 1: spaces only count as blank on both sides; a company with a TRN and a field of one space is refused with the true reason.
- Low 2: `vat_mark` finds the first mark in the order `carries_vat` checks; the refusal adds "The first VAT mark found:" and the row or line (the engine's row number, else the place). Eleven new labels, English and Arabic (Arabic unreviewed).
- Low 3: stays with Q-1030; the case of a new sale with the debit note box ticked is added there.
- Low 4: the words of the next slice are taken over (label, ADR-0183 point 7, compliance page, Q-1031).

## Files touched
- `print_formats/bilingual_tax_invoice.py` (`invoice_parties`), `print_formats/uae_party_facts.py` (`copied_parties`, `trn_not_current`, `copy_at_posting`), `print_formats/uae_invoice_facts.py` (`carries_vat`, `vat_mark`, `vat_mark_words`, `_refuse`), `i18n/document_labels.json`.
- Tests: `test_cmp_046_party_facts.py`, `test_cmp_046_invoice_facts.py` and `test_cmp_046_uae_tax_invoice.py` (fixtures hold the record's TRN, as a draft save does), `test_erp_030_label_catalogue.py` (hashes, 176 labels).
- `docs/decisions/ADR-0183-uae-party-facts-as-built.md`, `docs/compliance/uae-tax-invoice.md`, `docs/open-questions.md` (Q-1030, Q-1031).

## Decisions
- Strict match after taking spaces away; a blank field against a record with a TRN differs. A blank field is never filled from the record in silence: the posted invoice and its copy always agree.
- Not checked on the draft: a draft save has just filled the field from the record.
- Each new guard was taken out once in a scratch copy and a test turned red (12 of 12).

## Tokens or cost
Unknown.

## Next step
Eldon's line-by-line read and the RULES 42 review of PR #1182; the plain invoice page (closes card 32); Q-1030 before the VAT rate file is signed; Q-1031 with the UAE tax adviser.
