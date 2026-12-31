# Session log: cmp-046-exact-totals-fix2

Date: 2026-12-30
Author: partner
Tool and model: claude-code, Claude Opus 5.5, with an advisor (model not shown)
Plan IDs: CMP-046

## Summary
Round 2 of the exact invoice totals pull request (ADR-0188): the points of Eldon's side's review (findings 2 to 6) and of the round-2 fix-check (two Lows, two nits). Text and tests only. What the migration sets, skips and counts is unchanged; an error while counting open drafts now carries the repair words, as an error while setting the fractions already did. Eldon answered both cards of issue 950, comment 8234330179 (card 1 corrected in comment 8235016156) by button on 2026-12-30: card 1 "Yes to all three (Recommended)" (comment 8235750934, option A) and card 2 "Keep the older rule (Recommended)" (comment 8235754475), each a click, not a read of the code. The partner has answered neither; nothing here says otherwise.

## What changed
- ADR-0188, first lines: the two cards are listed one per line, each with Eldon's answer quoted with its comment id and "The partner has not answered"; card 1 names its correction (comment 8235016156: both directions, and a new option C). The (P) marks, point 2, Alternatives, Consequences and "Not decided here" say the same.
- ADR-0188 point 2: the stale sentence that listing the affected invoices is a choice the card does not offer is removed; the options A, B and C of the corrected card are named, with Eldon's A and the partner's answer still open. "Nothing is recalculated" is narrowed: the migration changes no posted document, but the engine works a posted document out again when it is changed later.
- ADR-0188 point 2, three more cases, by reading the engine's source (erpnext 15.129.2), not run, with file and line: an invoice or order made after the change from a quotation or order posted before it; a return against a supplier's bill posted before the change; a posted order whose items are changed afterwards with the engine's update of items. The first is the second cost Eldon was told of with his answer (an old quote of 105.00 may be billed as 105.35), as he asked; the other two were put to no founder. Only the two sales returns were measured (round 1, on a real bench).
- ADR-0188 point 1: a failed draft count also stops with the repair commands.
- INDEX row of ADR-0188: 0.01 for USD and EUR where none is set; 0.001 for KWD, BHD and OMR stays a proposal; names the correction.
- Q-1029: names card 1, its correction and Eldon's answer; the partner's is open. Q-1028 is about another subject (an audit spool file) and is unchanged.
- `uae-tax-invoice.md`: the two places that named the cards as unanswered now give Eldon's answers and say the partner's are open.
- `cmp_046_exact_totals.py`: the repair message is built by one helper; the draft count has its own error sentence ("the open drafts with a rounding adjustment could not be counted") with the same cause and repair. It stopped the install or migration before too; only the error type and words change.

## Tests
- `test_cmp_046_invoice_facts.py`: the nine document types are written out in the test and compared with the list and with what is counted; the repair words "Otherwise run ... run-patch --force ... and then ... migrate" are pinned in full; a draft count that fails stops with its own sentence, the cause and the repair, and not with the words for the fractions.
- Each new guard was taken out once in a scratch copy and a test turned red each time (a type dropped from the list, "Otherwise run" changed, the guard on the count removed, the count given the fractions' words).
- All `test_cmp_046_*` and `test_erp_030_*` files pass offline, 531 passed and 18 skipped (the real-bench tests skip, as before); docs, hygiene, secret and plan-independence checks pass, and the engine's lint step (`compileall`).

## Decisions
None here. Eldon's answers are recorded; the partner's answers to both cards are awaited.

## Tokens or cost
Unknown.

## Next step
The partner answers card 1 (as corrected) and card 2 of comment 8234330179; then the record takes the answer, and Eldon's line-by-line read of the money setting and the tax refusal (ADR-0031).
