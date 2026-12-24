# Session log: cmp-046-uae-vat-rate-check

Date: 2026-12-24
Author: partner
Tool and model: claude-code, Claude Opus 5.5 (builder, coordinator 249), with an advisor
Plan IDs: CMP-046

## Summary
CMP-046 slice 3b, which needs slice 3a merged first. The UAE print and posting compare each taxed line's posted VAT rate with the rate the UAE VAT file gives for the invoice's date of supply (ADR-0142 point 3, Q-945). Nothing is recomputed. The file is a draft, so nothing new prints.

## Files touched
- `print_formats/uae_invoice_routing.py`:
  - the rate comes from the file on the date of supply;
  - `tax.standardVatRate` is no longer read;
  - an invoice with no date of supply gets no rate code, because it is already refused for that.
- `print_formats/uae_invoice_facts.py`: `rate_refusals` runs at posting.
  - With a usable rate, a line at another rate, or one whose rate cannot be read, is refused.
  - With no usable rate, posting is not refused.
- `i18n/document_labels.json`: new label `uae_standard_rate_not_in_force` (Arabic unreviewed, ADR-0033). The hash pins in `test_erp_030_label_catalogue.py` were recomputed.
- Tests:
  - new `test_cmp_046_vat_rate_print.py`;
  - `test_cmp_046_uae_tax_invoice.py` now prints with a test-only signed copy;
  - `tests.yml` names the new file.
- `docs/compliance/uae-tax-invoice.md`:
  - ADR-0142 is recorded as accepted (2026-12-24), replacing "Proposed";
  - the rate section and the refusal table are updated;
  - the first-tax-row limit is stated.

## Decisions
- No founder decision was taken. The posting choice and the VAT row question go to the founders as cards in the coordinator's result.

## Tokens or cost
Unknown.

## Next step
- Settle how the VAT tax row is told apart.
- Ship the file to the engine.
- Accountant and lawyer sign-off, then the remaining CMP-046 slices.
