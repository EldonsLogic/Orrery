# Session log: cmp-046-answers-cleared-answer

Date: 2026-12-31
Author: partner
Tool and model: claude-code / claude-opus-5-5
Plan IDs: CMP-046

## Summary
The written record of the exact invoice totals (ADR-0188) now carries both founders' answers to card 1 (how far exact
totals reach: A, yes to all three extras, the effect on returns written in both directions) and card 2 (a discount off
the grand total for a UAE company without a TRN: A, keep the older rule). The partner answered both on 2026-12-31, "A as
recommended for all" (comment 8250066667); Eldon answered both on 2026-12-30 (8235750934, 8235754475). ADR-0188 stays
Proposed: no founder has accepted the record as a whole yet.

One stricter rule in the UAE invoice facts: an answer is cleared when the facts it rests on change, and posting
refuses it while it is blank. It applies to buyer registration, reverse charge and Implementing State, whose suggestions
rest on the invoice's facts. Written as an addendum to ADR-0142 point 1; Eldon's side reviews it on the pull request.

Checks: three new tests, each red without its part of the rule; all CMP-046 and the related ERP-030 and ERP-013 tests
green (542 passed, 18 skipped). Our check found no invoice refused at posting before that posts now.

## Files touched
- `apps/engine/change_engine/change_engine/print_formats/uae_invoice_facts.py`: the rule
- `apps/engine/change_engine/change_engine/tests/test_cmp_046_invoice_facts.py`: three tests
- `docs/decisions/ADR-0188-exact-invoice-totals-in-the-four-markets.md`: the answers to cards 1 and 2
- `docs/decisions/ADR-0142-uae-tax-invoice-facts-on-the-invoice.md`: addendum (the accepted text is unchanged)

## Decisions
- Cards 1 and 2 of comment 8234330179: A by both founders, recorded in ADR-0188.
- The cleared-answer rule: the partner's choice of 2026-12-31; Eldon's side reviews it on the pull request (Tier 3).

## Tokens or cost
Unknown.

## Next step
CMP-046: the coordinator updates the PLAN row, the INDEX row, Q-1029, `uae-tax-invoice.md` and the migration patch's
docstring with the answers. This change is published after the exact-totals pull request is on main.
