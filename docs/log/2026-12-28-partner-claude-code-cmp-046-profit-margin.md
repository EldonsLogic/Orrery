# Session log: cmp-046-profit-margin

Date: 2026-12-28
Author: partner
Tool and model: claude-code / Claude Opus 5.5 (builder, sub-agent of the coordinator); advisor consulted
Plan IDs: CMP-046

## Summary
CMP-046: [ADR-0142](../decisions/ADR-0142-uae-tax-invoice-facts-on-the-invoice.md) point 7 (Accepted) is built. A UAE invoice now states whether the sale is under the profit margin scheme (`custom_uae_profit_margin_scheme`, `Yes` or `No` with a blank option, `No` suggested on the draft). A blank or a `Yes` is refused. The wording Executive Regulation Art. 29(7) asks for stays an open question for the UAE tax lawyer. The release switch stays `pending`.

## Files touched
- `print_formats/uae_invoice_facts.py`:
  - the fifth special case in `FLAG_FIELDS`, last;
  - `No` suggested on a UAE draft;
  - `Yes` refused at posting (`uae_profit_margin_scheme_unsupported`); a blank is refused as `uae_special_cases_missing`, naming the field;
  - a record of who answered that was stored before the field (five letters) is read with "nobody" for the new answer, so code's earlier suggestions keep being renewed and a cleared answer stays cleared.
- `print_formats/uae_tax_invoice.py`: `_UNBUILT_FLAGS` gains `profit_margin_scheme`; the layout refuses it unless it is stated as `false`.
- `print_formats/uae_invoice_routing.py`: docstring only (the router reads `FLAG_FIELDS`).
- `patches/cmp_046_uae_profit_margin.py` (new), `patches.txt`, `hooks.py` (`never_skip_patches`). `patches/cmp_046_uae_invoice_facts.py` gains `run(patch)`, so both patches name their own repair.
- `i18n/document_labels.json`: two new labels (field and refusal); `uae_special_cases_missing` names the scheme too. Arabic unreviewed (ADR-0033).
- Tests: `test_cmp_046_invoice_facts.py` (new class `TestProfitMarginScheme`; six-letter records), `test_cmp_046_uae_tax_invoice.py` (the new case in the layout and the router), `test_erp_030_label_catalogue.py` (hashes renewed, 154 labels), `test_erp_030_net_total_discount.py` (`never_skip_patches` list), `erp_014_bench_probe.py` (the new answer on its UAE invoices).
- `docs/compliance/uae-tax-invoice.md`: the profit margin entry and point 7.

## Decisions
- None new. Choices where ADR-0142 leaves room, each the refusing side, for the coordinator to confirm:
  - `Yes` is refused at posting as well as at print. Point 7 says only "`Yes` is refused". The other `Yes` special cases post and the page refuses them.
  - Invoices posted before the patch keep a blank answer, and their UAE print is refused; nothing is filled in.
  - The new answer is part of the record of who answered (sixth letter).

## Existing sites
- **After the patch runs:** the new column is added, blank, on every Sales Invoice; posted invoices are not changed. A draft gets `No` suggested at its next save. A UAE invoice whose UAE print worked before is now refused for the blank answer (`uae_special_cases_missing`). Outside dev and test nothing prints (release switch `pending`).
- **Run twice:** `install_fields` finds every field as defined and changes nothing.
- **Between the code deploy and the migration:** a UAE company's invoice cannot be posted (`uae_invoice_facts_not_installed`).
- **A draft saved before the patch** and posted without another save is refused once (`uae_special_cases_missing`): posting fills nothing. The next draft save suggests `No`.
- **Way back:** revert the code. The column and its Custom Field stay, blank or answered, and nothing reads them. Old code reads a six-letter record as "nobody answered", so a draft saved in between treats its suggestions as a person's answers. Removing the field needs its own patch.

## Tests
- Written first, red without the change: 22 failing in `test_cmp_046_invoice_facts.py`, and the new cases in `test_cmp_046_uae_tax_invoice.py`.
- After the change, with `/tmp/c304-venv/bin/python -m pytest`, all pass. Counts are in the coordinator's result file.
- Five deliberate breaks in a scratch copy, each caught: padding removed, the posting refusal removed, the default blank, the layout flag removed, the patch missing from `never_skip_patches`.
- `services/studio/tests/test_product_samples.py` (Eldon's lane) passes unchanged. Its `uae()` sample payload will need `"profit_margin_scheme": False` once the UAE print opens there.
- Not run: a real bench (the patch on an engine), CI.

## Tokens or cost
Unknown.

## Next step
- CMP-046: ADR-0142 point 8 (party facts copied at posting, read with the reader's rights).
- The UAE tax lawyer: the wording Art. 29(7) asks for.

## Advisor (added in fix round 1)
- "advisor consulted" above names no model: the advisor was Claude Opus 5.5 (the advisor setting on our side). Fix round 1 also used the advisor, Claude Opus 5.5.

## Fix round 1 (review round 1 on PR #1160, 2026-12-29)
- Medium 1 (a draft saved between the code and the second patch lost who answered): `fill_defaults` no longer returns when any field is missing. It returns only without the record's own column; otherwise `_apply_defaults` handles every installed answer and leaves a missing one's letter as stored ("nobody"). `_keep_stored_source` stores the found record whenever that column exists. New helper `_has_field`, the same as on the stacked branch for point 8. Posting stays refused while any field is missing. Tests: class `TestHalfInstalled` (answers and records saved before the patch, a sent record, a record of the wrong length, notes and other companies, no record column, a sent sixth answer, posting refused).
- Low a: `docs/compliance/uae-tax-invoice.md` says again that a sale under the scheme left at `No` can print as an ordinary tax invoice with the VAT amount.
- Low b: `install_fields` also checks `print_hide`, `reqd`, `permlevel`, `fetch_from`, `depends_on`, `read_only_depends_on`, `set_only_once` and `ignore_user_permissions`.
- Low c: a test that a sixth answer beside a five-letter record counts as a person's.
- Question 2 (a changed customer gives `No`): not changed; see ADR-0182 point 3.
- New: [ADR-0182](../decisions/ADR-0182-uae-profit-margin-question-built-early.md) (Proposed, approved by nobody yet), the five points for the founders.
