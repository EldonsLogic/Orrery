# Session log: cmp-046-company-without-trn-fix1

Date: 2026-12-30
Author: partner
Tool and model: claude-code, Claude Opus 5.5, with an advisor (model not shown)
Plan IDs: CMP-046

## Summary
**Card 32 stays open until the plain invoice page exists.** A UAE company without a TRN can post an invoice without VAT, but the plain invoice the founders' answer names does not print yet; that page is the next slice of CMP-046.

Fix round 1 of PR #1182 after the partner side's first read (2 Medium, 2 Low, 1 Nit). Three more answers now carry VAT for a company without a TRN (raised by the buyer, a supply made by an agent, a supply in an Implementing State, each answered Yes), and so does a tax refund to tourists other than 0. This is the builder's strict reading, not part of card 32: such a company cannot post an invoice where one of those answers is truly Yes. The refusal's words name them, say to answer No only where No is true, and that a zero-rated or exempt mark from the item's record must be changed there. A draft that carries VAT reads no record for the plain-invoice question. Notes of such a company are kept as they are and written up as open question Q-1030; the engine's own zero-rated and exempt marks as Q-1031, with the wording corrected. No amount, rate or rounding changed.

## Findings and what was done
- Medium 1 (a note of a company without a TRN can post with VAT): kept, not built. Shown by a run to be so before this PR: on the base commit and on the PR's head, a credit note and a debit note with VAT and no original post, and no record is read. ADR-0178 point 1, accepted by both founders, says that while the rate pin is unsigned "a note posts as before and no record is read"; a refusal would read the company's record. No founder's answer on card 32 names notes. Written as Q-1030 (recommendation: refuse, before the VAT rate file is signed) and in ADR-0183 point 7.
- Medium 2 (card 32 half built): the first lines of ADR-0183, this log and the PR text say card 32 stays open until the plain page exists; the answered question in ADR-0183's Consequences says half built.
- Low 3: `carries_vat` counts the three answers and the tourist refund (non-zero or unreadable). The engine's UAE VAT return counts a non-zero `tourist_tax_return` as VAT (engine source, `regional/report/uae_vat_201/uae_vat_201.py`, version 15.129.2, read 2026-12-30). A refund of 0, blank or absent posts. Q-1031 asks the tax adviser about these too.
- Low 4: the zero-rated bullet of ADR-0183 point 7 and of the compliance page reworded from the engine source: the item record's marks reach the line with or without tax rows and come back at every draft save (frappe `get_invalid_links`, 15.131.0), so only the item's record removes them; the mark for a customer abroad only with tax rows, and it stays until a person unticks it.
- Nit 5: `plain_sale` returns before any read when the invoice carries VAT. A draft without VAT still reads the records twice.

## Files touched
- `apps/engine/change_engine/change_engine/print_formats/uae_invoice_facts.py`: `carries_vat` (three answers, tourist refund).
- `apps/engine/change_engine/change_engine/print_formats/uae_party_facts.py`: `plain_sale` asks about VAT first.
- `apps/engine/change_engine/change_engine/i18n/document_labels.json`: new words of `uae_supplier_trn_needed_for_vat` (English and Arabic; Arabic unreviewed).
- `apps/engine/change_engine/change_engine/tests/test_cmp_046_party_facts.py`, `tests/test_erp_030_label_catalogue.py`: the new cases; label hashes renewed.
- `docs/decisions/ADR-0183-uae-party-facts-as-built.md`, `docs/compliance/uae-tax-invoice.md`, `docs/open-questions.md` (Q-1030, Q-1031).

## Decisions
- Medium 1 kept as is because an accepted record (ADR-0178 point 1) is against reading a record for a note while the rate file is unsigned; the founders decide in Q-1030.
- Each new guard was taken out once in a scratch copy and a test turned red.

## Tokens or cost
Unknown.

## Next step
CMP-046: the plain invoice page (closes card 32); Q-1030 before the VAT rate file is signed; Q-1031 with the UAE tax adviser.
