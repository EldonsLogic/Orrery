# Session log: cmp-046-company-without-trn

Date: 2026-12-30
Author: partner
Tool and model: claude-code, Claude Opus 5.5, with an advisor (model not shown)
Plan IDs: CMP-046

## Summary
A UAE company without a TRN can now post an invoice that carries no VAT; one that carries VAT stays refused, with words that name both ways out. The plain invoice page is not built: the UAE tax invoice page refuses such an invoice with its own reason. The words of `uae_buyer_trn_missing` now name the way out. The founders' answers are written into ADR-0182 and ADR-0183 (Eldon's side's yes is approved on recommendation, on Eldon's general word of 2026-12-30, not his line-by-line read). No amount, rate or rounding changed.

## Files touched
- `apps/engine/change_engine/change_engine/print_formats/uae_invoice_facts.py`: `carries_vat` (the strict reading of "carries VAT"), two new codes, and the draft warning for a sale that posts but does not print.
- `apps/engine/change_engine/change_engine/print_formats/uae_party_facts.py`: at posting, no TRN refuses only an invoice that carries VAT (`uae_supplier_trn_needed_for_vat`); a TRN in the wrong format is refused as before; `plain_sale` for the draft warning.
- `apps/engine/change_engine/change_engine/print_formats/uae_invoice_routing.py`: a copy without a supplier TRN on an invoice without VAT is refused at print with `uae_plain_invoice_unsupported`.
- `apps/engine/change_engine/change_engine/i18n/document_labels.json`: two new labels and the new words of `uae_buyer_trn_missing` (English and Arabic; Arabic unreviewed).
- `apps/engine/change_engine/change_engine/tests/test_cmp_046_party_facts.py`, `tests/test_erp_030_label_catalogue.py`: tests for all of the above; label hashes renewed (164 labels).
- `docs/decisions/ADR-0183-uae-party-facts-as-built.md`: point 7, the answered questions, the founders' answers. `docs/decisions/ADR-0182-uae-profit-margin-question-built-early.md`: Eldon's side's answer. Both stay Proposed.
- `docs/compliance/uae-tax-invoice.md`: the rule and the new print refusal.

## Decisions
- Card 32 A (the partner, comment 8201257112) and Eldon's side's row 2 (comment 8202827930, approved on recommendation, on Eldon's general word of 2026-12-30): refuse only when the invoice carries VAT. Built as ADR-0183 point 7, read strictly; to be confirmed by a UAE tax adviser before the first real customer.
- Refusing a freight or fee row for a company without a TRN is the builder's strict choice, not part of card 32; the founders can narrow it.
- Each refusal was removed once in a scratch copy and a test turned red; one change (trimming spaces of the TRN) is equivalent to the reader's own trim.

## Tokens or cost
Unknown.

## Next step
CMP-046: the plain invoice page (a new locked layout without VAT, outside this slice's files); the notes of a company without a TRN (no supplier TRN check on notes today); whether the engine's own zero-rated mark may be ignored for a company without a TRN.
