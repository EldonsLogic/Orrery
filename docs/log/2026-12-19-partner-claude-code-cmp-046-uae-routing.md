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

## Fix round 1
Review round 1 (Claude Sonnet 5.5, at a3c2e21b): no Blocker or High, 3 Medium, 7 Low.
- M1: every refusal of the routed UAE print now uses the label catalogue, with the layout's own codes kept. 21 new messages, Arabic drafts unreviewed. The exact developer reason stays on the error's cause. Not changed: a branding fault, which the installed print cannot cause, and the unreviewed-Arabic refusal, which cannot be reached while `templateRef` is pending.
- M2: no ADR written; it waits for the founders. The compliance note lists the nine points it must settle.
- M3: a line without VAT is refused until its treatment is stated on the line. The engine's own zero-rated mark no longer counts as a statement.
- L1: the profit margin scheme is named as unbuilt. The engine's invoice holds no fact to refuse on.
- L2, L3: the note is corrected; facts read at print time are listed for a later slice.
- L4: address line 2 prints once, changed in the router only.
- L5: prices that include VAT are refused in plain words.
- L6: the pack's id, version, template list and TRN pattern are checked; the components folder itself is accepted as the configured folder.
- L7: tests with real pack files, and terms that hold only an image are refused. The PR size is not reduced.

Checks: the new tests were run before the fix and failed. 98 tests OK after it. 7,776 adapter and print results for Saudi, other, unknown, inexact and blank company countries are identical to a3c2e21b. 37 checks were broken on purpose: 35 caught, and the other two after a test case was added for each. No live engine bench was run.

## Tokens or cost
Unknown.

## Next step
CMP-046 slice 2: install the invoice fields (needs `hooks.py` and `patches.txt`, held by ERP-030), and put the standard VAT rate in the AE pack and its schema with an official source.

## Line-by-line review, one change (2026-12-20)
Eldon's line-by-line review at 0810127a accepted 20 of 21 items and asked for one change (item 7): outside dev and test, the pack status must also be `certified` or `regulated`, as the pack loader requires. Built by Claude Opus 5.5.
- `uae_invoice_routing.py`: the release check refuses every other status, also a missing one or one that is not text, with the existing code `uae_tax_invoice_not_released`. The `templateRef` check stays; both are needed.
- The loader's own set cannot be imported: its module needs the JSON Schema library, which the engine image does not have. The router holds the two names, and a test reads the loader's source and fails if the two sets differ.
- Tests: the named test now covers both accepted statuses with and without the layout reference. New tests cover every other schema status, a missing status and unusable values, in production, in an unknown environment and with none set.
- `docs/compliance/uae-tax-invoice.md`: the refusal table, the pack read note and points 2 and 5 of the ADR list. The router still does not repeat the loader's other production checks (evidence status, test-only mark, certification records, companion manifest). They stay on the ADR list.
- Checks: 100 tests OK. 14 deliberate breaks in a scratch copy (13 of the release check, 1 of the loader's own set) were all caught. No live engine bench was run.
- Next: a fix-check and a fresh RULES 42 security review by a different model at the new commit, then Eldon's record for it.
