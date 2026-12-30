# Session log: cmp-046-plain-invoice-fix1

Date: 2026-12-30
Author: partner
Tool and model: claude-code, Claude Opus 5.5, with an advisor (model not shown)
Plan IDs: CMP-046

## Summary
Fix round 1 of PR #1186 (the plain invoice page of a UAE company without a TRN). It answers the first full read: two Mediums, four Lows and a Nit. No amount, rate or rounding changed. The tax invoice page and every other page print byte for byte as before (the pinned render hashes are unchanged).

## What changed
- Medium 1 and 2: the plain page now refuses in its own words, never the tax invoice's code or heading.
  - The router decides "plain" first, then runs the tax invoice's unbuilt-case check only on the tax path, in the same order as before.
  - Ten cases, each with its own code and words: another currency, a credit or debit note, terms, an amendment reason, an item discount (or a price below the list price), a cash or non-trade discount, a line whose discount share is above its amount, an advance, several deliveries and a rounded total. The profit margin scheme answered Yes keeps its own existing words (the plain path no longer runs the tax invoice's check that named it).
  - Each refusal ends with one sentence on what can still be done: a posted invoice cannot be changed, so the company's accountant cancels and amends it, correcting what is named. Not for a note.
  - One list in the code (`uae_invoice_facts.plain_blockers`) feeds the page and a warning on the draft, under a plain invoice heading (two headings: "can be posted" and "beside what stops posting"). Posting still allows these invoices; whether it should refuse them is a question for the founders.
  - The draft is still not told of: a note (notes skip the draft checks for every company, as before), the tax invoice's title in a name or an item, and amounts that do not agree (only the finished page shows them).
  - A blocker added later to the tax invoice's list stays refused on the plain page (passed through, not dropped).
  - `plain_sale` is back for the draft (no record read for an invoice that carries VAT, #1182 Nit 5).
  - A note never holds a copy, so its words follow its own company TRN and VAT; it is refused either way.
  - The tax invoice's "the company is in the UAE" rule is kept on the plain path in the plain words (a copy without the UAE is already refused when read).
- Low 3: the half-fils line gets its own words (`uae_plain_invoice_line_discount_too_large`), only for a line with a real share of the invoice discount. It is a known refusal, not a fix: the shared amount check is unchanged, and the printed line could not add up exactly.
- Low 4: a name or item holding the tax invoice's title is refused in words that say so (`uae_plain_invoice_title_words`), only when every layout problem is of that kind. The literal guard is unchanged.
- Low 5: on the plain page only, hidden direction marks, zero-width spaces, the word joiner and the byte order mark are left off the free texts (invoice number, names, address lines, item code, descriptions), on the snapshot copy. A number, date, currency, country, VAT field or TRN holding one is still refused (tested). The Arabic and Persian joiners and the direction marks stay. The brand name is not covered. Other pages are unchanged.
- Low 6: the release switch reads a pack of any shape and says "not released" instead of raising. Through the real loader the case was already coded (`uae_country_pack_unavailable`, checked with a real pack file); the reader reached it by replacing the loader.
- Nit 7: a test of the seller TRN mask that turns red when only the mask is taken out.
- Labels: 14 new, 1 removed (`uae_plain_invoice_content_unsupported`), 192 in the documents group. Arabic marked unreviewed. Label and key hashes renewed.
- ADR-0183 point 7 and the compliance page say the same.

## Tests
- New and changed tests in `test_cmp_046_plain_invoice.py` and `test_cmp_046_party_facts.py`. One case table drives three checks: the draft is warned with the code, posting still posts, the page refuses with the same code and the closing sentence.
- Tests written first and red before the code; the Nit 7 test passed at once (the mask was there), its proof is the removal check.
- Each new guard was taken out once in a scratch copy (32 removals): every one turned a test red.
- `test_cmp_046_*`, `test_erp_030_*`, `test_erp_013_uae_opening*`: 519 passed, 14 skipped. `test_erp_007_*`, `test_erp_016_*`: 263 passed, 1 skipped.

## Not checked
A real engine or bench; the Arabic wording (native review); print to PDF.

## Tokens or cost
Unknown.

## Next step
The coordinator commits and pushes; then a fix-check by the same reviewer model.
