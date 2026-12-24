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

## Fix round 1
Builder Claude Opus 5.5 (coordinator 252) worked through review round 1 of PR #976 (reviewer Claude Sonnet 5.5). The behaviour is unchanged except for the line-rate check below.
- **Medium, posting open without a usable rate.** The partner decided on 2026-12-24 (option A) that posting stays open while the file is unsigned and only the print refuses. `docs/compliance/uae-tax-invoice.md` makes "the file is on the engine and reviewed" a release condition. The test that shows today's behaviour names it.
- **Medium, which tax row is VAT.** The partner decided on 2026-12-24 (option A) that the accountant names the VAT account and the code reads the VAT from it. That is not built yet: the first tax row with a rate still decides. The doc names both cases, `[0, 5]` and `[0, 15]`.
- **Medium, notes.** The doc says credit and debit notes skip the rate check at posting, and that this must close before Art. 60 notes are built. Tests pin both points: posting lets a note through, and the print refuses every note.
- **Lows.**
  - A line's `item_tax_rate` that cannot be read as one rate gives `uae_vat_rate_not_standard`, in the UAE print and at posting. That covers bad text, a value that is not a number, and two different rates.
  - The shared adapter is unchanged.
  - One gap stays: an in-memory mapping with a value that is not a number still stops in the shared adapter.
  - The doc's #916 lines are corrected, the label count now says 17, and the 0.05 tax-row case is explained in the doc.
- **Found while testing.** The main merge brought in an ERP-025 test that prints a UAE invoice with the real draft file. It fails at this head, and the CI run was on the older head, so `python-tests` will fail on #976 until that test changes in #976. The fix is an import and one call in a file outside this PR's list (exact change in the coordinator's result).
