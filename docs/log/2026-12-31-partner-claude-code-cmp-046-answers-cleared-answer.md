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
Proposed: no founder has accepted the record as a whole yet, and Eldon's line-by-line read and the RULES 42 review of
the money setting and the tax refusal are still pending.

The UAE invoice answers on a save that suggests nothing (a draft of a company outside the UAE, or a credit or debit
note), written as a proposed addendum to ADR-0142 point 1:
- A new customer, and an amendment's first save, ask all six answers again on every save, as the accepted text says;
  an answer typed in that same save is cleared too. The date of supply stays. A posted or cancelled invoice is never
  changed.
- Buyer registration, reverse charge and Implementing State rest on facts (the TRN, the billing and the delivery
  address, and for reverse charge the buyer's answer). An answer to one of them given on such a save stays tied to its
  facts: when one of them changes it is cleared and asked at posting, unless it is code's own value, which is renewed
  at the next UAE draft save or cleared by the save that posts when the facts no longer support it. On a UAE draft
  such an answer is kept while its facts stand and code still suggests an answer.
- A person's answer on an ordinary UAE draft is kept as before ("An answer a person gave is kept") and checked at
  posting. Clearing is silent; posting asks with the existing message.
- A person's own answer, or code's new suggestion shown on a UAE draft, now posts in a few cases where the code before
  refused: after an amendment or a change of customer, whose old answers are now asked again, and where an answer a
  person typed on a UAE draft is now recorded as the person's.

Market tag change: CMP-046 (ADR-0165)

## Review round 1
Reader on the partner's side: Claude Sonnet 5.5. Eldon's side: Claude Sonnet 5.6 (changes requested). Builder and
fixer: Claude Opus 5.5.
- Market tag line missing (Eldon's side, Blocker 1): added above.
- An answer given on a save that suggests nothing survived a later change of its facts (Eldon's side, High 2): fixed;
  such an answer stays tied to its facts, and a change of one of them clears it.
- The rule written wider than the code (Eldon's side, High 3; partner side, M1): the addendum now says exactly what is
  cleared and when, and that a person's answer on a UAE draft is kept. Whether to clear that one too is a founders'
  question, not built.
- "Only stricter" was not true (partner side, M2): removed; the addendum names what posts now.
- A pending approval dropped from ADR-0188 (Eldon's side, Medium 4): put back word for word.
- A citation of the partner's answer for the old-quote cost (Eldon's side, Medium 5): Eldon's comment cited; the card's
  own words quoted.
- Missing tests (partner side, L1; Eldon's side, Low 6): tests for reverse charge's facts each alone, a suggestion that
  turns blank, the note and draft halves of the posting check, a new customer, an amendment and the answers given on a
  save that suggests nothing. Each part of the rule was turned off once; each turns a test red. A real-engine test,
  `test_cmp_046_company_trn_real_bench` `test_05` (a debit note's draft: a new customer, an amendment, Implementing
  State and the delivery address), first runs in CI at this head.
- Silent clearing (partner side, L2; Eldon's side, Low 7): stated in the addendum; the message is unchanged.
- Comments and test names (partner side, L3): they state the rule.

Checks: `test_cmp_046_invoice_facts` and the related CMP-046, ERP-030 and ERP-013 tests green; an offline matrix of
saves and postings, this change against the code before it (numbers in the pull request).

## Files touched
- `apps/engine/change_engine/change_engine/print_formats/uae_invoice_facts.py`: the rule
- `apps/engine/change_engine/change_engine/tests/test_cmp_046_invoice_facts.py`: tests
- `apps/engine/change_engine/change_engine/tests/test_cmp_046_company_trn_real_bench.py`: `test_05` on a real bench
- `docs/decisions/ADR-0188-exact-invoice-totals-in-the-four-markets.md`: the answers to cards 1 and 2
- `docs/decisions/ADR-0142-uae-tax-invoice-facts-on-the-invoice.md`: addendum (the accepted text is unchanged)
- `docs/compliance/uae-tax-invoice.md`: the answers and one sentence on the rule

## Decisions
- Cards 1 and 2 of comment 8234330179: A by both founders, recorded in ADR-0188.
- The ADR-0142 addendum: proposed by the partner's side; Eldon's side reviews it on the pull request (Tier 3).

## Tokens or cost
Unknown.

## Next step
CMP-046: Eldon's side's Tier 3 review of this pull request (ADR-0031 line by line, RULES 42). If the founders want a
person's answer on an ordinary UAE draft cleared when its facts change, that is a change of ADR-0142 point 1 for both.
