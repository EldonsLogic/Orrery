# Session log: cmp-046-plain-invoice-lows

Date: 2026-12-30
Author: partner
Tool and model: claude-code / claude-opus-5-5 (builder child of the coordinator), with an advisor (model not shown)
Plan IDs: CMP-046

## Summary
This session closes the open Lows and Nits of the merged PRs #1182 and #1186 that need no founder's answer. Two lines now get a draft warning and a print refusal in their own words, instead of "details or amounts are incomplete": a plain invoice line whose stored amount is half a fils off quantity x price, and a line with an exemption reason. Posting is unchanged. On the plain page the parties' countries and U+061C are cleaned like the other printed texts, and a "Tax Invoice" title split by U+200C is refused while the joiner itself still prints. Two messages now say only what is true. A person's answer to the three questions whose suggestion is always No (raised by the buyer, an agent's supply, the profit margin scheme) is now also kept on saves that skip the defaults. A new real-bench class shows that the engine refills the company TRN on a draft save and not when a saved draft is posted. No amount, rate or rounding changed.

Review round 1 of PR #1193: two more lines get their own words on the draft and the page (a price or a line's share of the invoice discount with more than 2 decimals, and a line whose quantity times its price is below zero), and an exemption reason is read as the converter sends it (a 0 in the second field too). The printed and the refused invoices are the same as before; only the words change. The texts now say that the U+200C title guard reads one printed field at a time. The tests cover the fields and keys the review named, the bench class cleans up step by step and gives the company's default tax templates back, and the line amount uses the page's 80-digit arithmetic.

## Files touched
- `apps/engine/change_engine/change_engine/print_formats/uae_invoice_facts.py`: `plain_blockers` gets four cases (`_line_amount_disagrees`, an exemption reason on a line, `_line_off_the_fils`, `_line_below_zero`); `_keep_stored_source` keeps a person's change to those three answers (`_ALWAYS_NO`).
- `apps/engine/change_engine/change_engine/print_formats/uae_invoice_routing.py`: the plain path cleans the parties' countries and U+061C (`_plain_print_view`) and refuses the title behind U+200C (`_title_behind_non_joiner`), before the page renders.
- `apps/engine/change_engine/change_engine/print_formats/branded_documents.py`: one comment on countries, now true (no code).
- `apps/engine/change_engine/change_engine/i18n/document_labels.json`: four new labels, and new words for `uae_supplier_trn_not_current` and `uae_plain_invoice_not_released` (English and Arabic; the Arabic is unreviewed).
- `apps/engine/change_engine/change_engine/tests/test_cmp_046_plain_invoice.py`, `test_cmp_046_party_facts.py`, `test_cmp_046_invoice_facts.py`: tests for each guard, and for the fields and keys PR #1193 review Low 4 named.
- `apps/engine/change_engine/change_engine/tests/test_erp_030_label_catalogue.py`: label pins renewed (196 labels).
- `apps/engine/change_engine/change_engine/tests/test_cmp_046_company_trn_real_bench.py`: new real-bench class, wired in the live-only list of `.github/workflows/tests.yml` and in the module list of `infra/dev/docker/run_real_bench_ci.py` (one line each, added by the coordinator). It ran green on a stack of this session's own, before its clean-up was made step by step in review round 1 (that version was not run).
- `docs/decisions/ADR-0183-uae-party-facts-as-built.md` (Proposed): point 7 says what is built now: countries and hidden marks, the cases refused in the plain page's own words, what the draft is not warned of, and the U+200C guard, one field at a time.
- `docs/compliance/uae-tax-invoice.md`, `docs/PLAN.md` (CMP-046 row), `docs/open-questions.md` (Q-1031): corrected to what main holds.

## Decisions
- None. The exemption reason stays a warning, not a refusal at posting: Q-1031 asks the adviser.

## Market tag
The text of the CMP-046 row of the plan changed; its market tag stays AE.

Market tag change: CMP-046 (ADR-0165)

## Tokens or cost
Unknown.

## Next step
CMP-046: the review of this change. Then Q-1030 and Q-1031, and the two Q-1026 drafts, which were prepared on paper for the founders. The row stays `doing`.
