# Session log: cmp-046-exact-totals

Date: 2026-12-30
Author: partner
Tool and model: claude-code / claude-opus-5-5 (builder child of the coordinator), with an advisor (model not shown)
Plan IDs: CMP-046

## Summary
Rows 1a to 1c of issue 950, comment 8202565111, as both founders answered them. A company of ours in the UAE, Saudi Arabia, Egypt or Qatar now bills exact totals: AED 105.35 stays 105.35. Our app sets each listed currency's smallest fraction to its own minor unit at install and at the next migration: 0.01 for two decimals, 0.001 for three. A currency that already has a fraction is left alone. Posted documents do not change; a draft takes the exact total at its next save. A UAE invoice whose total the page could never print is now refused at posting, with the reason and the way out: a total still rounded, and a discount after VAT unless it is a plain sale of a company without a TRN. Notes are not judged here (until the rate file is signed a UAE note posts unchecked, as before). We compute nothing: the engine rounds as before, now to the minor unit.

## Files touched
- `apps/engine/change_engine/change_engine/patches/cmp_046_exact_totals.py` (new): sets each listed currency's fraction where none is set, reads it back, and stops the install or migration with the repair when it does not stick.
- `apps/engine/change_engine/change_engine/hooks.py`, `patches.txt`: run it at install, and once on each existing site at its next migration.
- `apps/engine/change_engine/change_engine/print_formats/uae_invoice_facts.py`: `total_refusals`, called by `check_before_posting`, and named on the draft under the heading of what will not post.
- `apps/engine/change_engine/change_engine/i18n/document_labels.json`: two new labels (English and Arabic; the Arabic is unreviewed).
- `apps/engine/change_engine/change_engine/tests/test_cmp_046_invoice_facts.py`, `test_cmp_046_party_facts.py`: tests for each guard (25 code changes tried, each turns a test red); `test_erp_030_label_catalogue.py`, `test_erp_030_net_total_discount.py`: pins renewed (198 labels; the patches a migration cannot skip).
- `apps/engine/change_engine/change_engine/tests/test_cmp_046_company_trn_real_bench.py`: `test_04` on the real bench: the dirham has its fraction from our install, AED 105.35 posts exact, a rounded total is warned and refused, and a save after the repair posts.
- `docs/decisions/ADR-0188-exact-invoice-totals-in-the-four-markets.md` (new, Proposed).
- `docs/PLAN.md` (CMP-046 row), `docs/open-questions.md` (Q-1029): status words.

## Decisions
- [ADR-0188](../decisions/ADR-0188-exact-invoice-totals-in-the-four-markets.md), Proposed: both founders said yes to the rule (comments 8202925967 and 8231768566); the record and the code wait for both founders' approval of the pull request.

## Market tag
The text of the CMP-046 row of the plan changed; its market tag stays AE.

Market tag change: CMP-046 (ADR-0165)

## Tokens or cost
Unknown.

## Next step
CMP-046: the review of this change (Tier 3, RULES 42). The founders' answer on the ADR-0135 site rule, which keeps a plain invoice with a discount off the grand total from being saved (ADR-0188, Consequences). The row stays `doing`.
