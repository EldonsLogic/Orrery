# Session log: cmp-046-uae-tax-invoice

Date: 2026-12-16
Author: partner
Tool and model: claude-code, Claude Opus 5.5 (implementation sub-agent; advisor: stronger reviewer model)
Plan IDs: CMP-046

## Summary
Slice 1 of CMP-046:
- The branded invoice gets a UAE full tax invoice layout, locked as `tax_invoice_ae` and built from Cabinet Decision 52/2017 Art. 59(1).
- ERP-007's own neutral print now refuses a UAE supplier or an AED invoice, as the branded neutral print already did (Q-553).

## Precondition: the official text
- The English and Arabic consolidated texts of Cabinet Decision 52/2017 were fetched from the Ministry of Finance on 2026-12-16. URLs, page numbers and SHA-256 hashes are in [docs/compliance/uae-tax-invoice.md](../compliance/uae-tax-invoice.md).
- The English file says it is "not an official translation"; the Arabic text is the binding one.
- The Art. 59 list in Q-553 matches both texts. The consolidation now runs up to Cabinet Decision 149/2026, which amends only Art. 60(1)(a).
- The Arabic title "فاتورة ضريبية", the TRN term "رقم التسجيل الضريبي" and the supply-date term "تاريخ التوريد" come from the Arabic Art. 59.

## Files touched
- `apps/engine/change_engine/change_engine/print_formats/uae_tax_invoice.py` (new): `render_branded_uae_tax_invoice_html`.
  - Requires the supplier's name, address and TRN, and a supplier in the UAE.
  - Requires the recipient's name and address; prints the recipient's TRN when given.
  - Prints the supply date when it differs from the issue date. Lines and totals print in AED, with the tax-invoice engine amount check (ADR-0031): 2 decimals, and a line amount that needs rounding must come from the engine.
  - Refuses with stable codes: simplified invoices, currencies other than AED, reverse charge, invoices raised by the buyer, and credit or debit notes.
- `print_formats/bilingual_tax_invoice.py`:
  - The UAE check and `UaeTaxInvoiceModeUnavailable` moved here from `branded_documents`, which re-exports both.
  - `render_tax_invoice_html` refuses neutral mode for UAE invoices.
  - The error message now points at the UAE layout; the error code is unchanged.
- `print_formats/branded_documents.py`: imports the moved names. Behaviour is unchanged.
- `print_formats/document_layout.py`: new locked kind `tax_invoice_ae`. The header must carry both the Arabic title and the English words "Tax Invoice"; the seller region must carry the TRN and the address.
- `print_formats/document_labels.py`: three new labels (title, TRN, supply date). They are unreviewed (ADR-0033), so production refuses them.
- `tests/test_cmp_046_uae_tax_invoice.py` (new): 23 tests.
- `docs/compliance/uae-tax-invoice.md` (new): sources, the Art. 59(1) item-by-item map, and the open points.
- `docs/PLAN.md`: CMP-046 set to `doing`.

## Tests
- `test_cmp_046_uae_tax_invoice.py`, `test_erp_007_bilingual_tax_invoice.py`, `test_erp_016_branded_templates.py` and `test_erp_037_review_lows.py` together: 285 tests, OK (1 skipped). Run in a scratch venv with the pinned `hijridate==2.6.0`.
- The CMP-005 Hijri suites also pass.
- Without `hijridate`, the same 40 Hijri tests fail on clean `origin/main` and on this branch alike. The failure sets were diffed and are identical, so they come from the environment.
- Not run: `test_erp_037_branded_real_bench.py`, because it needs a live bench.
- CI lists the engine test files explicitly, so `.github/workflows/tests.yml` must add `test_cmp_046_uae_tax_invoice.py`. That change is outside this task's paths.

## Decisions
- The recipient's name and address are required on every full tax invoice. The Arabic of Art. 59(1)(c) reads that way and it is the stricter reading; UNVERIFIED until a lawyer confirms.
- The simplified tax invoice is deferred, for two reasons: the AED 10,000 limit belongs in the AE country pack, and Art. 59(16) switches the simplified invoice off under e-invoicing.
- Only AED invoices print; the renderer never converts currencies.
- Following the advisor, Saudi and ZATCA code paths are untouched.
- The payload must state `reverse_charge: false` (fail closed), so a reverse-charge supply never prints without the Art. 59(1)(l) statement. The buyer-raised refusal depends on the caller sending `raised_by_buyer`.
- Customer-visible change: until a router sends UAE companies to the new layout, the installed invoice print on a UAE site shows the `uae_tax_invoice_mode_unavailable` error instead of a neutral invoice. No bench test prints a UAE or AED invoice through ERP-007 (grep checked).

## Advisor calls
2 calls: one before choosing the approach and one before done.

## Tokens or cost
Unknown.

## Next step
CMP-046 slice 2 or a follow-up, by the lane owner:
- the simplified invoice, using the pack threshold and the e-invoicing status;
- invoices in other currencies, with the engine's AED amounts and exchange rate;
- reverse charge, with its statement and Decree-Law reference;
- invoices raised by the buyer, and Art. 60 tax credit notes;
- routing the adapter's automatic mode to `tax_invoice_ae`;
- pointing the AE pack's `pending:ae_tax_invoice_mode` template reference at this layout;
- native Arabic review of the three labels;
- the lawyer check (RULES 33), and the ADR and security review (RULES 42).
