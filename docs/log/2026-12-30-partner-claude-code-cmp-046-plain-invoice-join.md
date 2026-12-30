# Session log: cmp-046-plain-invoice-join

Date: 2026-12-30
Author: partner
Tool and model: claude-code, Claude Opus 5.5, with an advisor (model not shown)
Plan IDs: CMP-046

## Summary
The plain invoice page now sits on top of the latest head of PR #1182 (its fix round 2). That round makes one rule: the company's TRN on a UAE invoice is the one on the Company record at posting, never the invoice's own field. The merge had conflicts in eight files. Here they are settled and the meaning of the two together checked. No amount, rate or rounding changed, and the tax invoice page is unchanged.

## How the conflicts were settled
- Code:
  - kept #1182's new rule (`trn_not_current`, `TRN_NOT_CURRENT`, `vat_mark`, `vat_mark_words`)
  - kept this slice's removals: `plain_sale`, `PLAIN_INVOICE_UNSUPPORTED` and the label `uae_plain_invoice_unsupported` had no other user once the plain page prints
- Labels: this slice's four, then #1182's twelve, so 179 keys in the documents group. Each key was checked three ways (base, each side, result), and both label hashes and the keys hash were renewed. No render pin changed.
- Docs: ADR-0183 point 7, the compliance page and Q-1030 keep both sides' facts.
  - Joined in one sentence: an invoice posted before the company's TRN was added prints as a plain invoice; a draft saved before it was added is refused until it is saved again.
  - Q-1030 now says that the test keeping the UAE VAT rate file unsigned turns red if the file is signed, and that its message names the question.
- ADR-0183 point 1: the draft warning judges the record. The plain page follows the copy.
  - A copy written before this round took the invoice's own field first, else the record's. A blank copy therefore means both were blank, and such an invoice still prints as a plain invoice.
  - A copy that holds a TRN the record had already lost stays on the tax invoice path, and the stored copy cannot show it. Outside dev and test no UAE invoice prints today; whether any site holds such a copy was not checked.

## The page and the rule read the same number
- At posting the copy holds the Company record's TRN. Posting refuses an invoice whose own field differs, so a posted invoice's field and copy agree from this round on.
- At print the router reads the copy only (`stored_parties`), never the invoice's field or the live record. So:
  - a company that registers later keeps its old invoices without VAT as plain invoices
  - a company that loses its TRN never gets its old invoices printed as plain invoices: with VAT they stay tax invoices, without VAT they stay refused, as before

## Tests
- `test_cmp_046_plain_invoice.py`:
  - `_no_vat` now holds a blank `company_tax_id`, as a draft save fills it for a company without a TRN. Without that, posting would refuse the invoice with the new rule.
  - New class `TestTheCopyChoosesThePageNotTheFieldOrTheRecord`: posted through the posting check without a TRN, then the company registers: plain, no TRN shown. A copy with a TRN, then the record loses it: with VAT the tax invoice; without VAT refused with the tax invoice's reasons; never the plain page. The invoice's own field against the copy, both ways.
  - These three passed on their first run (the router already reads the copy). Proof that they guard it, in a scratch copy: the router reading the invoice's field turned 1 of them red; the router reading the live record turned all 3 red.
- `test_cmp_046_party_facts.py`:
  - the draft-warning test uses #1182's fixture without a TRN and expects no message
  - the test of `plain_sale` (#1182 Nit 5, no record read for the plain question) is removed with the function
  - #1182's record test no longer calls `plain_sale`; it checks that the copy takes the record's TRN, and that a draft whose field holds a badly formed TRN, with VAT and a record with a good TRN, gets no warning (judged field first it is warned of a bad TRN; checked in a scratch copy)
- `test_erp_030_label_catalogue.py`: label hashes and keys hash renewed (179 keys).

## Tokens or cost
Unknown.

## Next step
The coordinator commits the merge. Still open, as before: Eldon's side's answer on an invoice discount on the grand total; the UAE tax adviser and the native Arabic review before the first real customer.
