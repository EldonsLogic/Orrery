# Session log: cmp-046-uae-routing

Date: 2026-12-19
Author: partner
Tool and model: claude-code, Claude Opus 5.5 (builder for the coordinator)
Plan IDs: CMP-046

## Summary
The installed invoice print now sends a UAE company to the UAE tax invoice layout and refuses, in plain words, every fact the posted invoice does not state. No UAE invoice prints on a real site yet: the invoice fields and the pack's standard VAT rate are still missing.

## Files touched
- `apps/engine/change_engine/change_engine/print_formats/uae_invoice_routing.py`: new; payload from the posted invoice, refusals, release gate.
- `apps/engine/change_engine/change_engine/print_formats/bilingual_tax_invoice.py`: the Company country routes the installed print; a UAE company is never taken for a Saudi one.
- `apps/engine/change_engine/change_engine/print_formats/document_labels.py`: 12 refusal messages, Arabic drafts unreviewed.
- `apps/engine/change_engine/change_engine/tests/test_cmp_046_uae_tax_invoice.py`: routing and release-gate tests.
- `docs/compliance/uae-tax-invoice.md`: the routing section.

## Decisions
- The AE pack's `templateRef` is unchanged. The brief asked for the change; ADR-0125 item 6 (Accepted) forbids it until the Arabic review, the lawyer's answer and `AE-release`. The router uses that reference as its release switch outside dev and test.
- Missing facts are refused, never defaulted (ADR-0125 item 5). ADR-0125 does not say who states them. The invoice fields, `templateRef` as the release switch, the `tax.standardVatRate` name, the rounding refusals and the direct pack read are this slice's proposals and need the founders' agreement in a short ADR.
- ADR-0125 routing items: the remarks fallback, per-row rounding and the rate check are settled in code; discounts the page cannot show are refused.

## Checks
- Saudi, Qatari, Egyptian, Bahraini and unrecognised or blank company countries: 960 adapter and print results are identical to main.
- Each new check was broken on purpose in a scratch copy; the tests caught all 26 after one test was added.
- The code was written before its tests, not after.
- Nothing outside the print code relied on the old UAE error (searched the whole repo and the ERP-017 email branch).
- Not run: a live engine bench.

## Tokens or cost
Unknown.

## Next step
CMP-046 slice 2: install the invoice fields (needs `hooks.py` and `patches.txt`, held by ERP-030), and put the standard VAT rate in the AE pack and its schema with an official source.
