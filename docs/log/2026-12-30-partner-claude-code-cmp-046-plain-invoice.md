# Session log: cmp-046-plain-invoice

Date: 2026-12-30
Author: partner
Tool and model: claude-code, Claude Opus 5.5, with an advisor (model not shown)
Plan IDs: CMP-046

## Summary
The plain invoice page of card 32. A UAE company without a TRN at posting now gets a plain invoice for an invoice that carries no VAT, in place of the refusal `uae_plain_invoice_unsupported`. The page is a new locked kind, `plain_invoice_ae`: title "Invoice" / "فاتورة", names and addresses, lines without a VAT column, and the grand total. It never shows "Tax Invoice" / "فاتورة ضريبية", a tax number line, a VAT column, a rate or a VAT total. The copy made at posting decides, so a company that gets its TRN later keeps its old invoices plain. Notes stay refused. No amount, rate or rounding changed, and the existing pages print byte for byte as before.

Founders' words (card 32): the partner, issue 950, comment 8201257112 (2026-12-29T22:00Z), card 32: "Refuse at posting only when the invoice carries VAT; without VAT it posts and prints a plain invoice. A UAE tax adviser confirms it before the first real customer. Own small slice of `CMP-046` after #1161". Eldon's side, comment 8202827930 (2026-12-29T23:05Z), approved on recommendation, on Eldon's general word of 2026-12-30, row "8201485213 row 2, a UAE company without a tax number": "Refuse only when the invoice carries VAT; without VAT it posts and prints a plain invoice. A UAE tax adviser confirms it before the first real customer". It is not Eldon's line-by-line read under ADR-0031.

## What was built
- `document_layout.py`: the locked kind `plain_invoice_ae` (regions as the UAE tax invoice, its own required labels). The kind spec can now name forbidden words, forbidden labels and an exact title. Forbidden words are checked over the whole page. Forbidden labels are checked in header cells, totals and party details, so an item or a company name may still hold them. The other kinds name none of these, so they are checked as before.
- `branded_documents.py`: `render_branded_uae_plain_invoice_html`. It refuses VAT in any form by itself, whatever its caller checked. The line and total regions can leave out the VAT column and the taxable and VAT totals; the existing calls are unchanged.
- `uae_invoice_routing.py`: the plain branch prints the page. The page has a release switch of its own, checked in place of the tax invoice's, so releasing the tax invoice does not release it and the plain page does not wait for it. What it still refuses, and what it does not ask, is listed in ADR-0183 point 7.
- Four new labels (English and Arabic, Arabic unreviewed): `plain_invoice_title`, `uae_plain_invoice_not_released`, `uae_plain_invoice_content_unsupported`, `uae_plain_invoice_details_disagree`.

## Decisions
- A customer's TRN is left off the plain page on purpose: the founders' "plain invoice" and the brief's rule (no tax number line) point that way. To be confirmed by the tax adviser with card 32.
- An item discount, terms and an amendment reason are refused rather than printed or dropped, as on the tax invoice. An advance, several deliveries and a rounded total are refused as on the tax invoice. The founders can narrow these.
- An invoice discount on the grand total (the engine's default basis) prints on the plain page, while the tax invoice keeps refusing it. Without a tax row the engine spreads the same discount onto the lines on either basis (engine source read, not run; cited in ADR-0183 point 7). The page shows it in the lines' Discount column and on an information row ("included in line amounts"); `check_amounts` checks it, and the page asks that the lines and rows carry the whole discount exactly (`check_amounts` allows one unit off on a grand-total basis, for a VAT share). A cash or non-trade discount stays refused. This is the builder's reading, an open question to Eldon's side.
- The plain page waits for its own entry in the AE pack outside dev and test. The pack schema has no template kind for it yet, so that change comes after the tax adviser's word.

## Open points of #1182's fix-check, closed here
- Low A: the message of the test that keeps the UAE VAT rate file unsigned now also names Q-1030, so the file is not signed before notes of a company without a TRN are settled.
- Low B: the zero-rated mark is filled only while the line's mark is empty (`fetch_if_empty`), so once ticked it stays after the item changes. The refusal's words, ADR-0183 point 7, the compliance page and Q-1031 now say: for an exempt mark, change the item's record and save; for a zero-rated mark, change the item's record, then untick the mark on the line. Checked again in the engine source (erpnext 15.129.2 `regional/united_arab_emirates/setup.py` line 23, frappe 15.131.0 `model/document.py` lines 2575-2579 and 2622-2643), read, not run.
- The Arabic refusal words now say "tax refunded to tourists" (the word for tax was missing). Arabic unreviewed; label hashes renewed.

## The draft warning and ADR-0183
- The draft of a company without a TRN, without VAT, is no longer told the invoice does not print (`uae_invoice_facts`). `uae_party_facts.plain_sale`, the code `PLAIN_INVOICE_UNSUPPORTED` and the label `uae_plain_invoice_unsupported` had no other user and are removed; label hashes renewed.
- ADR-0183's first lines and its Consequences heading say card 32 is built in the code, and name what is still open.

## Tests
- New `test_cmp_046_plain_invoice.py`, written first and red before the code. Each new guard was taken out once in a scratch copy, and a test turned red each time (39 of 39, the three word changes of #1182's fix-check and the discount and draft changes included).
- `test_erp_030_label_catalogue.py`: label hashes renewed and the plain page's render pinned.
- `test_cmp_046_party_facts.py`: the test that expected the old refusal now expects the plain page; the draft of such an invoice gets no message; the test of `plain_sale` is removed with it.
- An invoice discount on the grand total: the same invoice posts and prints from its copy, and the lines less the discount give the printed total; both bases print the same page, also with three lines and an uneven spread; the tax invoice still refuses it; a discount that does not add up, one unit short, or a cash discount is refused.
- The existing pages rendered before and after the change are byte-identical (tax invoices, quote, purchase order, delivery note, statement, receipt, UAE tax invoice).

## Tokens or cost
Unknown.

## Next step
Eldon's side answers the reading on an invoice discount on the grand total. Before the first real customer: the UAE tax adviser confirms the plain invoice, and the native Arabic review.
