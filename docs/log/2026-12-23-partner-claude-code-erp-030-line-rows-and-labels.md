# Session log: erp-030-line-rows-and-labels

Date: 2026-12-23
Author: partner
Tool and model: claude-code, Claude Opus 5.5 (builder for coordinator 217; advisor Opus 5.5, 2 calls)
Plan IDs: ERP-030

## Summary
The labels of the bilingual tax invoice (ERP-007) and of the branded documents (ERP-016, ERP-025, CMP-046) moved from Python dicts to one JSON catalogue in the engine's `i18n/` folder with a `reviewed` flag per label, as the partner chose on PR 709 (question 2, answer A, 2026-12-10). Every printed document is byte-identical to the output before the move, pinned by a new test.

## State of the four parts of the row
- Platform footer label: not done, on purpose. The partner's answer on PR 709 (question 1, answer A): the Arabic label "مدعوم من المنصة" is reviewed by a native reader first, then the footer is swapped, with the CMP-005 test step set to the test environment in the same PR. The label is still unreviewed, so the footer keeps "Powered by Seshna".
- Token-based styles: done before this session (`print_formats/bilingual_tax_invoice.py`, the `:root` block from `document_tokens()`).
- Line discount and document discount allocation on ERP-007's own line rows: done in PR 716; the Discount column stays 0.00 for engine invoices because the printed unit price is already the net price (partner, PR 709 question 3, answer A).
- Labels to the i18n catalogue: done in this session.

## Files touched
- `apps/engine/change_engine/change_engine/i18n/document_labels.json`: new catalogue, generated from the old dicts by a script (no wording typed by hand). Groups: invoice, invoice_titles, invoice_fallbacks (the two inline fallbacks), vat_categories, documents.
- `apps/engine/change_engine/change_engine/i18n/document_label_catalogue.py`: new loader; fails closed on a malformed catalogue, a duplicate key, a key in both label groups, or an unreviewed label in a group ERP-007 prints without the review gate.
- `apps/engine/change_engine/change_engine/print_formats/bilingual_tax_invoice.py`, `print_formats/document_labels.py`: build the same dicts under the same names from the catalogue.
- `apps/engine/change_engine/change_engine/tests/test_erp_030_label_catalogue.py`: new; label hashes (Arabic and English) and the HTML hashes of 12 documents, all taken from the code before the move, plus the loader's refusals.

## Decisions
- None new. Applies the partner's PR 709 answers (questions 1 to 3).
- The ERP-007 groups carry `reviewed: true`: it records how the code has treated them since ERP-007 (never gated), not a new review. Stated in the catalogue's `about`. No record of a native review of these labels was found (UNVERIFIED); whether they count as reviewed is put to the founders in the PR.
- The new test renders with the brand token values of 2f956559 frozen in the test, so a token change in `docs/brand/` (Eldon's lane) cannot break it.
- Tier 3 proposed (ADR-0035): the legally required tax-invoice wording now lives in `i18n/document_labels.json`.

## Tokens or cost
Unknown.

## Next step
- ERP-030 footer: after the native review of "مدعوم من المنصة", swap the ERP-007 footer to the `powered_by` label and set the CMP-005 test step to the test environment (outside this session's paths). Then the row can be set done.

## Fix round 1 (coordinator 218 and 219; fixer Claude Opus 5.5)
Findings from two round-1 reviews at 7fe2852a: ours (Claude Sonnet 5.5) and Eldon's side (Claude Sonnet 5.6).
- CI: `test_erp_030_label_catalogue.py` gets its own step in `.github/workflows/tests.yml` (after CMP-046, same `PYTHONPATH`), so `python-tests` no longer stops at the unmapped-test check and the hashes run in CI. On a copy, each of five single-label edits and a renamed title, a deleted `S` and a deleted `E` fails that command.
- Loader: pins the exact keys, in order, of the four groups printed without the review gate (30 invoice labels, 6 titles, 2 fallbacks, S/Z/E/O); refuses Unicode Cf and Cc in any label (none shipped). Comment on those groups reworded: the flag must be true and records no native review. Docstring says what a bad file does on the engine (read from Frappe 15.126.0 in a local engine image): every Jinja render on the site fails until it is fixed; nothing prints with wrong words.
- Test: an approval is the flag plus the key in `NATIVE_APPROVED`; the duplicate-key test finds its line by key. No pinned label or render hash changed.
- Docs: ADR-0140 (Proposed) records the partner's PR 709 answer and the guards for legal wording in data; INDEX line; Q-933 asks the partner whether the plain invoice's labels need a native review on record (not answered).
- No printed word, amount, VAT or rounding code changed; no review flag changed.

## Fix round 2 (coordinator 219; fixer Claude Opus 5.5)
Eldon's line-by-line review at d9a8c83d (50 items): changes requested, documents only; code, size and all 108 labels accepted.
- ADR-0140 (still Proposed): his changes 1 to 5 word for word: the approving PR names the native review date and where the sign-off is kept; the ungated-groups rule now cites RULES 32 and ADR-0033 decision 3 and says Q-933 is open; the source of the UAE Arabic labels (Article 59, link in `uae-tax-invoice.md`); a refused file stops renders, but a wrong word in a well-formed file still loads; the open point says this PR changes no flag.
- Q-933 (still OPEN, not answered): his change 6 word for word: option (b) now says what a block takes in code, both options cover the footer and Hijri month names, and three wording doubts against ZATCA's invoicing guide (accessed 2026-12-23) go to the native reader.
- Each cited fact was checked in the repo (RULES 32, ADR-0033 decision 3, `label_pair` at `document_labels.py:43` and 60, the Arabic Art. 59 source in `uae-tax-invoice.md`) and the three ZATCA wording doubts in the Arabic guide's text.
- No code, label, flag or other row changed.
